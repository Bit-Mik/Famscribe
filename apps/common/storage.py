import hashlib
import posixpath
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from django.conf import settings
from django.contrib.staticfiles import finders
from django.contrib.staticfiles.storage import StaticFilesStorage
from django.core.files.storage import FileSystemStorage
from storages.backends.s3 import S3Storage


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
