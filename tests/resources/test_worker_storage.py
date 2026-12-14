import asyncio
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from flask import Flask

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
    monkeypatch.setattr(
        worker_storage, "get_resources_bucket", lambda: SimpleNamespace(delete=delete)
    )
    monkeypatch.setattr(worker_storage, "put_resource_object", put)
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
    monkeypatch.setattr(
        worker_storage, "get_resources_bucket", lambda: SimpleNamespace(delete=delete)
    )
    with pytest.raises(RuntimeError, match="D1 unavailable"):
        worker_storage.delete(resource)
    worker_storage.delete(resource)
    assert deleted == [resource.file_path] * 2
    assert repository.delete_private_resource.call_count == 2


@pytest.mark.parametrize(
    ("method", "headers", "status", "expected_bytes"),
    [
        ("GET", {}, 200, b"abcdef"),
        ("GET", {"Range": "bytes=2-4"}, 206, b"cde"),
        ("HEAD", {}, 200, None),
        ("GET", {"If-None-Match": '"file-etag"'}, 304, None),
    ],
)
def test_view_uses_metadata_to_select_which_bytes_to_fetch(
    monkeypatch, method, headers, status, expected_bytes
):
    import sys

    monkeypatch.setitem(sys.modules, "pyodide.ffi", SimpleNamespace(run_sync=asyncio.run))
    monkeypatch.setitem(sys.modules, "js", SimpleNamespace(Object=SimpleNamespace(new=dict)))
    resource = Resource(7, "practice.pdf", "team-1/" + "a" * 32, 1)
    bucket = SimpleNamespace(
        head=AsyncMock(return_value=SimpleNamespace(size=6, etag="file-etag", uploaded=0)),
        get=AsyncMock(return_value=SimpleNamespace(body=expected_bytes)),
    )
    monkeypatch.setattr(worker_storage, "get_resources_bucket", lambda: bucket)
    monkeypatch.setattr(worker_storage, "stream_resource_body", lambda body: iter([body]))

    with Flask(__name__).test_request_context(method=method, headers=headers):
        response = worker_storage.view(resource, "application/pdf")

    assert response.status_code == status
    assert response.headers["Content-Disposition"] == "inline; filename=practice.pdf"
    bucket.head.assert_awaited_once_with(resource.file_path)
    if expected_bytes is None:
        bucket.get.assert_not_awaited()
    else:
        assert b"".join(response.response) == expected_bytes
        if status == 206:
            assert response.headers["Content-Range"] == "bytes 2-4/6"
            assert response.content_length == 3
            bucket.get.assert_awaited_once_with(
                resource.file_path, {"range": {"offset": 2, "length": 3}}
            )
        else:
            assert response.content_length == 6
            bucket.get.assert_awaited_once_with(resource.file_path)
