"""Private resource objects for Flask requests served by the Worker."""
import re
from uuid import uuid4

from flask import Response, abort, request
from werkzeug.utils import send_file

from features.resources import resource_repository
from libs.logging.logging import logger


def _bucket():
    return request.environ["workers.env"].RESOURCES


def _key(resource):
    if not re.fullmatch(rf"team-{resource.team_id}/[0-9a-f]{{32}}", resource.file_path):
        raise ValueError("Resource has no private object key")
    return resource.file_path


async def _put(bucket, key, file):
    from js import FixedLengthStream
    from pyodide.ffi import to_js

    size = file.seek(0, 2)
    file.seek(0)
    stream = FixedLengthStream.new(size)
    writer = stream.writable.getWriter()
    put = bucket.put(key, stream.readable)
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


def upload(file, filename, team_id):
    from pyodide.ffi import run_sync

    key = f"team-{team_id}/{uuid4().hex}"
    bucket = _bucket()
    try:
        run_sync(_put(bucket, key, file))
        resource_repository.create_resource(filename, key, team_id)
    except Exception:
        # Remove even an insert whose acknowledgment was lost. The key belongs
        # exclusively to this attempt, including when filenames are identical.
        for attempt in range(2):
            try:
                run_sync(bucket.delete(key))
                resource_repository.discard_upload(team_id, key)
                break
            except Exception:
                if attempt:
                    logger.exception("Resource upload cleanup pending for %s", key)
                    raise
        raise


def delete(resource):
    from pyodide.ffi import run_sync

    # R2 delete is idempotent. Keep the row until deletion is acknowledged
    # so another DELETE can finish after an R2 or D1 failure.
    run_sync(_bucket().delete(_key(resource)))
    resource_repository.delete_private_resource(resource)


def _chunks(body):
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


def view(resource, mime_type):
    from io import BytesIO
    from pyodide.ffi import run_sync
    from js import Object

    key = _key(resource)
    bucket = _bucket()
    info = run_sync(bucket.head(key))
    if not info:
        abort(404)
    response = send_file(
        BytesIO(), request.environ, mimetype=mime_type, download_name=resource.filename,
        as_attachment=mime_type != "application/pdf", conditional=False,
        etag=info.etag, last_modified=info.uploaded,
        response_class=Response,
    )
    response.content_length = info.size
    response.make_conditional(request, accept_ranges=True, complete_length=info.size)
    if request.method == "HEAD" or response.status_code == 304:
        return response
    if response.status_code == 206:
        interval = response.content_range
        options = Object.new(range=Object.new(offset=interval.start, length=interval.stop - interval.start))
        obj = run_sync(bucket.get(key, options))
    else:
        obj = run_sync(bucket.get(key))
    if not obj:
        abort(404)
    response.response = _chunks(obj.body)
    return response
