"""Serve an authorized file with either a full response or a single byte range."""

import re
from mimetypes import guess_type
from pathlib import Path

from botocore.exceptions import ClientError
from django.http import FileResponse, Http404, HttpResponse
from django.utils.http import content_disposition_header

from apps.common.storage import BudgetedR2Storage

RANGE_PATTERN = re.compile(r'([0-9]{0,19})-([0-9]{0,19})')


class FileSlice:
    def __init__(self, file, length):
        self.file = file
        self.remaining = length

    def read(self, size):
        data = self.file.read(min(size, self.remaining)) if self.remaining else b''
        self.remaining -= len(data)
        return data

    def close(self):
        self.file.close()


def range_error(size):
    return HttpResponse(status=416, headers={'Content-Range': f'bytes */{size}'})


def range_bounds(specification, size):
    first, last = specification
    if first:
        start = int(first)
        end = min(int(last), size - 1) if last else size - 1
    else:
        start = max(0, size - int(last))
        end = size - 1
    return start, end


def local_response(storage, name, specification, options):
    if specification is None:
        return FileResponse(storage.open(name, 'rb'), **options)
    size = storage.size(name)
    if not specification or not size:
        return range_error(size)
    start, end = range_bounds(specification, size)
    if start > end:
        return range_error(size)
    file = storage.open(name, 'rb')
    try:
        file.seek(start)
    except BaseException:
        file.close()
        raise
    length = end - start + 1
    response = FileResponse(FileSlice(file, length), status=206, **options)
    response['Content-Range'] = f'bytes {start}-{end}/{size}'
    response['Content-Length'] = length
    return response


def r2_response(storage, name, specification, options):
    if specification == ():
        return range_error(storage.size(name))
    try:
        obj = storage.get_object(
            name, byte_range='bytes=' + '-'.join(specification) if specification else None
        )
    except ClientError as error:
        metadata = error.response['ResponseMetadata']
        if metadata['HTTPStatusCode'] != 416:
            raise
        content_range = metadata.get('HTTPHeaders', {}).get('content-range', '')
        if content_range.startswith('bytes */') and content_range[8:].isdigit():
            return range_error(int(content_range[8:]))
        return range_error(storage.size(name))

    content_range = obj.get('ContentRange')
    response = FileResponse(obj['Body'], status=206 if content_range else 200, **options)
    response['Content-Length'] = obj['ContentLength']
    if content_range:
        response['Content-Range'] = content_range
    return response


def serve_file(request, storage, name, *, attachment=False, content_type=None, public=False):
    specification = None
    range_header = request.headers.get('Range', '')
    # This route supplies no validators. A conditional range falls back to the full response.
    if (
        request.method == 'GET'
        and not request.headers.get('If-Range')
        and range_header.lower().startswith('bytes=')
    ):
        match = RANGE_PATTERN.fullmatch(range_header[6:].strip())
        specification = match.groups() if match and any(match.groups()) else ()
        if specification and not specification[0] and not int(specification[1]):
            specification = ()
        if specification and all(specification) and int(specification[0]) > int(specification[1]):
            specification = ()

    options = {
        'as_attachment': attachment,
        'filename': Path(name).name,
        'content_type': content_type,
    }
    try:
        if request.method == 'HEAD':
            response = HttpResponse(
                content_type=content_type or guess_type(name)[0] or 'application/octet-stream'
            )
            response['Content-Length'] = storage.size(name)
            response['Content-Disposition'] = content_disposition_header(
                attachment, options['filename']
            )
        else:
            open_response = (
                r2_response if isinstance(storage, BudgetedR2Storage) else local_response
            )
            response = open_response(storage, name, specification, options)
    except OSError as error:
        raise Http404 from error
    except ClientError as error:
        if error.response['ResponseMetadata']['HTTPStatusCode'] == 404:
            raise Http404 from error
        raise
    response['Accept-Ranges'] = 'bytes'
    response['Cache-Control'] = 'public, max-age=300' if public else 'private, no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    return response
