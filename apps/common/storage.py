from pathlib import Path
from urllib.parse import quote

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from storages.backends.s3 import S3Storage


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
    def url(self, name, parameters=None, expire=None, http_method=None):
        return settings.MEDIA_URL + quote(str(name), safe='/')
