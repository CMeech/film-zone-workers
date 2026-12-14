"""Private resource objects for Flask requests served by the Worker."""
from collections.abc import Iterator
from http import HTTPStatus
from io import BytesIO, SEEK_END
import re
from typing import TYPE_CHECKING, BinaryIO
from uuid import uuid4

from flask import Response, abort, request
from werkzeug.utils import send_file

from features.resources import resource_repository
from features.resources.resource import Resource
from libs.logging.logging import logger

if TYPE_CHECKING:
    from pyodide.ffi import JsProxy


def get_resources_bucket() -> "JsProxy":
    return request.environ["workers.env"].RESOURCES


def get_resource_key(resource: Resource) -> str:
    # The same database column can also contain a legacy filesystem path.
    if not re.fullmatch(rf"team-{resource.team_id}/[0-9a-f]{{32}}", resource.file_path):
        raise ValueError("Resource has no private object key")
    return resource.file_path


async def put_resource_object(
    bucket: "JsProxy", resource_key: str, file: BinaryIO
) -> None:
    from js import FixedLengthStream
    from pyodide.ffi import to_js

    # R2 needs the stream's length up front. Read the upload in chunks to
    # avoid holding a second full copy in memory.
    size = file.seek(0, SEEK_END)
    file.seek(0)
    stream = FixedLengthStream.new(size)
    writer = stream.writable.getWriter()
    put = bucket.put(resource_key, stream.readable)
    try:
        while chunk := file.read(64 * 1024):
            await writer.write(to_js(chunk))
        await writer.close()
        await put
    except Exception:
        try:
            await writer.abort()
        finally:
            try:
                await put
            except Exception:
                pass
        raise


def upload(file: BinaryIO, filename: str, team_id: int) -> None:
    from pyodide.ffi import run_sync

    resource_key = f"team-{team_id}/{uuid4().hex}"
    bucket = get_resources_bucket()
    try:
        run_sync(put_resource_object(bucket, resource_key, file))
        resource_repository.create_resource(filename, resource_key, team_id)
    except Exception:
        # Remove even an insert whose acknowledgment was lost. The key belongs
        # exclusively to this attempt, including when filenames are identical.
        for attempt in range(2):
            try:
                run_sync(bucket.delete(resource_key))
                resource_repository.discard_upload(team_id, resource_key)
                break
            except Exception:
                if attempt:
                    logger.exception("Resource upload cleanup pending for %s", resource_key)
                    raise
        raise


def delete(resource: Resource) -> None:
    from pyodide.ffi import run_sync

    # R2 delete is idempotent. Keep the row until deletion is acknowledged
    # so another DELETE can finish after an R2 or D1 failure.
    run_sync(get_resources_bucket().delete(get_resource_key(resource)))
    resource_repository.delete_private_resource(resource)


def stream_resource_body(body: "JsProxy") -> Iterator[bytes]:
    from pyodide.ffi import run_sync

    reader = body.getReader()
    try:
        while True:
            result = run_sync(reader.read())
            if result.done:
                return
            yield result.value.to_bytes()
    finally:
        run_sync(reader.cancel())


def view(resource: Resource, mime_type: str) -> Response:
    from js import Object
    from pyodide.ffi import run_sync

    resource_key = get_resource_key(resource)
    bucket = get_resources_bucket()
    metadata = run_sync(bucket.head(resource_key))
    if not metadata:
        abort(404)

    # Werkzeug needs a file-like object to build the download headers, so
    # give it an empty BytesIO. The response body will stream directly from R2.
    response = send_file(
        BytesIO(),
        request.environ,
        mimetype=mime_type,
        download_name=resource.filename,
        as_attachment=mime_type != "application/pdf",
        conditional=False,
        etag=metadata.etag,
        last_modified=metadata.uploaded,
        response_class=Response,
    )
    # Resolve cache validators and ranges against the real object size
    # before asking R2 for any file bytes.
    response.content_length = metadata.size
    response.make_conditional(request, accept_ranges=True, complete_length=metadata.size)
    if request.method == "HEAD" or response.status_code == HTTPStatus.NOT_MODIFIED:
        return response

    if response.status_code == HTTPStatus.PARTIAL_CONTENT:
        requested_range = response.content_range
        # Werkzeug gives a start and an exclusive stop. R2 takes a start and length.
        range_options = Object.new(
            offset=requested_range.start,
            length=requested_range.stop - requested_range.start,
        )
        read_options = Object.new(range=range_options)
        resource_object = run_sync(bucket.get(resource_key, read_options))
    else:
        resource_object = run_sync(bucket.get(resource_key))
    if not resource_object:
        abort(404)
    response.response = stream_resource_body(resource_object.body)
    return response
