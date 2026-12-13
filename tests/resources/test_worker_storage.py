import asyncio
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from features.resources import worker_storage
from features.resources.resource import Resource


def test_ambiguous_insert_retries_cleanup_for_only_its_own_key(monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "pyodide.ffi", SimpleNamespace(run_sync=asyncio.run))
    deleted = []

    async def delete(key):
        deleted.append(key)
        if len(deleted) == 1:
            raise RuntimeError("lost delete acknowledgement")

    stored = []

    async def put(bucket, key, stream):
        stored.append(key)

    repository = Mock()
    repository.create_resource.side_effect = RuntimeError("lost insert acknowledgement")
    monkeypatch.setattr(worker_storage, "resource_repository", repository)
    monkeypatch.setattr(worker_storage, "_bucket", lambda: SimpleNamespace(delete=delete))
    monkeypatch.setattr(worker_storage, "_put", put)
    with pytest.raises(RuntimeError, match="insert acknowledgement"):
        worker_storage.upload(BytesIO(b"x"), "same.pdf", 2)
    key, = stored
    assert key.startswith("team-2/")
    assert deleted == [key, key]
    assert all(call.args == (2, key) for call in repository.discard_upload.call_args_list)


def test_delete_can_finish_after_d1_failure(monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "pyodide.ffi", SimpleNamespace(run_sync=asyncio.run))
    resource = Resource(7, "same.pdf", "team-1/" + "a" * 32, 1)
    deleted = []

    async def delete(key):
        deleted.append(key)

    repository = Mock()
    repository.delete_private_resource.side_effect = [RuntimeError("D1 unavailable"), None]
    monkeypatch.setattr(worker_storage, "resource_repository", repository)
    monkeypatch.setattr(worker_storage, "_bucket", lambda: SimpleNamespace(delete=delete))
    with pytest.raises(RuntimeError, match="D1 unavailable"):
        worker_storage.delete(resource)
    worker_storage.delete(resource)
    assert deleted == [resource.file_path] * 2
    assert repository.delete_private_resource.call_count == 2
