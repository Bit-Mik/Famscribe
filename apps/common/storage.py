import hashlib
import os
import posixpath
from contextlib import closing
from pathlib import Path
from shutil import copyfileobj
from tempfile import SpooledTemporaryFile
from urllib.parse import quote
from uuid import uuid4

from botocore.exceptions import ClientError
from django.conf import settings
from django.contrib.staticfiles import finders
from django.contrib.staticfiles.storage import StaticFilesStorage
from django.core.files.base import File
from django.core.files.storage import FileSystemStorage
from storages.backends.s3 import S3Storage
from storages.utils import clean_name

from apps.common import r2_budget


class DevelopmentStaticFilesStorage(StaticFilesStorage):
    """Refresh local assets when their contents change, including already-open browser tabs."""

    def url(self, name):
        url = super().url(name)
        path = finders.find(name)
        if not path:
            return url
        try:
            with open(path, 'rb') as asset:
                version = hashlib.file_digest(asset, 'sha256').hexdigest()[:12]
        except OSError:
            return url
        return f'{url}{"&" if "?" in url else "?"}v={version}'


class PrivateFileSystemStorage(FileSystemStorage):
    @property
    def base_location(self):
        return settings.PRIVATE_MEDIA_ROOT

    def url(self, name):
        return settings.MEDIA_URL + quote(str(name), safe='/')

    def _legacy_path(self, name):
        from django.utils._os import safe_join

        return Path(safe_join(settings.LEGACY_MEDIA_ROOT, name))

    def _open(self, name, mode='rb'):
        if not super().exists(name) and self._legacy_path(name).is_file():
            from django.core.files import File

            return File(self._legacy_path(name).open(mode))
        return super()._open(name, mode)

    def exists(self, name):
        return super().exists(name) or self._legacy_path(name).is_file()

    def size(self, name):
        if not super().exists(name) and self._legacy_path(name).is_file():
            return self._legacy_path(name).stat().st_size
        return super().size(name)


class PrivateS3Storage(S3Storage):
    file_overwrite = False

    def get_available_name(self, name, max_length=None):
        directory, filename = posixpath.split(str(name).replace('\\', '/'))
        unique_name = posixpath.join(directory, uuid4().hex, filename)
        return super().get_available_name(unique_name, max_length=max_length)

    def url(self, name, parameters=None, expire=None, http_method=None):
        return settings.MEDIA_URL + quote(str(name), safe='/')


class BudgetedR2Storage(PrivateS3Storage):
    request_classes = {
        'PutObject': True,
        'ListObjects': True,
        'ListObjectsV2': True,
        'ListMultipartUploads': True,
        'GetObject': False,
        'HeadObject': False,
        'HeadBucket': False,
    }

    @property
    def budget_bucket(self):
        return f'{self.endpoint_url.rstrip("/")}/{self.bucket_name}'

    @property
    def connection(self):
        connection = super().connection
        connection.meta.client.meta.events.register(
            'before-send.s3', self._reserve_request, unique_id='famscribe-r2-budget'
        )
        return connection

    def _reserve_request(self, event_name, **kwargs):
        operation = event_name.rsplit('.', 1)[-1]
        if operation == 'DeleteObject':
            return  # Cloudflare does not bill deletes.
        if operation not in self.request_classes:
            raise r2_budget.R2BudgetExceeded('This cloud storage request is unavailable.')
        upload = None
        if operation == 'PutObject':
            upload = getattr(self._connections, 'upload', None)
            if upload is None:
                raise r2_budget.R2BudgetExceeded('This cloud storage request is unavailable.')
        r2_budget.reserve_request(
            self.budget_bucket,
            class_a=self.request_classes[operation],
            preflight=operation in ('ListObjectsV2', 'ListMultipartUploads'),
            upload=upload,
        )

    def verify_empty_bucket(self):
        def check_empty():
            client = self.connection.meta.client
            objects = client.list_objects_v2(Bucket=self.bucket_name, MaxKeys=1)
            if objects.get('Contents') or objects.get('IsTruncated'):
                raise r2_budget.R2BudgetExceeded('Choose a new, empty R2 bucket.')
            pending = client.list_multipart_uploads(Bucket=self.bucket_name, MaxUploads=1)
            if pending.get('Uploads') or pending.get('IsTruncated'):
                raise r2_budget.R2BudgetExceeded('Choose an R2 bucket with no pending uploads.')

        r2_budget.verify_empty_bucket(self.budget_bucket, check_empty)

    def _save(self, name, content):
        cleaned = clean_name(name)
        key = self._normalize_name(cleaned)
        content.seek(0, os.SEEK_END)
        size = content.tell()
        content.seek(0)
        # One PUT avoids multipart requests and billable unfinished upload parts.
        params = self._get_write_parameters(key, content)
        params.update(StorageClass='STANDARD', IfNoneMatch='*')
        self._connections.upload = (key, size)
        try:
            self.connection.meta.client.put_object(
                Bucket=self.bucket_name, Key=key, Body=content, ContentLength=size, **params
            )
        finally:
            del self._connections.upload
        r2_budget.confirm_upload(key)
        return cleaned

    def get_object(self, name, *, byte_range=None):
        key = self._normalize_name(clean_name(name))
        options = {'Range': byte_range} if byte_range else {}
        try:
            return self.connection.meta.client.get_object(
                Bucket=self.bucket_name, Key=key, **options
            )
        except ClientError as error:
            if error.response['ResponseMetadata']['HTTPStatusCode'] == 404:
                raise FileNotFoundError(name) from error
            raise

    def _open(self, name, mode='rb'):
        if mode != 'rb':
            raise ValueError('R2 files can only be opened for binary reads.')
        obj = self.get_object(name)
        target = SpooledTemporaryFile(max_size=self.max_memory_size)
        try:
            with closing(obj['Body']) as body:
                copyfileobj(body, target, length=64 * 1024)
            target.seek(0)
        except BaseException:
            target.close()
            raise
        return File(target, name=clean_name(name))

    def delete(self, name):
        key = self._normalize_name(clean_name(name))
        r2_budget.delete_confirmed_upload(
            self.budget_bucket,
            key,
            lambda: self.connection.meta.client.delete_object(Bucket=self.bucket_name, Key=key),
        )
