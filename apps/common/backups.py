"""Local SQLite/upload snapshots and verified, non-overwriting recovery."""

import hashlib
import json
import os
import shutil
import sqlite3
import tarfile
import tempfile
import time
from pathlib import Path, PurePosixPath

from django.conf import settings
from django.core.management.base import CommandError
from django.utils import timezone

FORMAT = 'famscribe-local-backup-v1'
MAX_BYTES = 20 * 1024**3


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def check_database(path):
    with sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True) as database:
        if database.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
            raise CommandError('Database integrity check failed.')
        if database.execute('PRAGMA foreign_key_check').fetchone() is not None:
            raise CommandError('Database foreign-key check failed.')


def copy_uploads(source, target):
    if source.is_symlink():
        raise CommandError('Upload roots and files must not be symlinks.')
    if not source.exists():
        return
    for directory, dirs, files in os.walk(source, followlinks=False):
        current = Path(directory)
        if any((current / name).is_symlink() for name in dirs + files):
            raise CommandError('Refusing to follow an upload symlink.')
        for name in files:
            original = current / name
            if not original.is_file():
                raise CommandError('Uploads must be ordinary files.')
            destination = target / original.relative_to(source)
            destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            before = original.stat()
            shutil.copyfile(original, destination)
            after = original.stat()
            if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                raise CommandError(
                    'An upload changed during backup. Retry in a quiet maintenance window.'
                )


def backup_local(output):
    config = settings.DATABASES['default']
    if (
        not config['ENGINE'].endswith('sqlite3')
        or getattr(settings, 'USE_CLOUD_STORAGE', False)
        or settings.STORAGES['default']['BACKEND'] != 'apps.common.storage.PrivateFileSystemStorage'
    ):
        raise CommandError(
            'This command covers only local SQLite and private filesystem uploads. Use provider-native backups for PostgreSQL/cloud storage.'
        )
    source = Path(config['NAME']).absolute()
    if source.is_symlink() or not source.is_file():
        raise CommandError('The source database must be an existing ordinary SQLite file.')
    output = Path(output).absolute()
    if output.exists() or output.is_symlink():
        raise CommandError('Backup output already exists; choose a new filename.')
    roots = {
        'private': Path(settings.PRIVATE_MEDIA_ROOT).absolute(),
        'legacy': Path(settings.LEGACY_MEDIA_ROOT).absolute(),
    }
    if any(output.resolve().is_relative_to(root.resolve()) for root in roots.values()):
        raise CommandError('Store backups outside upload directories.')
    output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.TemporaryDirectory(prefix='.famscribe-backup-', dir=output.parent) as directory:
        work = Path(directory)
        snapshot = work / 'db.sqlite3'
        deadline = time.monotonic() + 30

        def progress(*args):
            if time.monotonic() > deadline:
                raise CommandError('SQLite backup timed out. Retry without active writers.')

        with sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True) as original:
            with sqlite3.connect(snapshot) as copied:
                original.backup(copied, pages=128, progress=progress)
        check_database(snapshot)
        for name, root in roots.items():
            copy_uploads(root, work / name)
        files = sorted(p for p in work.rglob('*') if p.is_file())
        entries = {
            p.relative_to(work).as_posix(): {'bytes': p.stat().st_size, 'sha256': digest(p)}
            for p in files
        }
        if sum(v['bytes'] for v in entries.values()) > MAX_BYTES or len(entries) > 100000:
            raise CommandError('Snapshot exceeds the local restore limit (20 GiB / 100,000 files).')
        (work / 'manifest.json').write_text(
            json.dumps(
                {'format': FORMAT, 'created_at': timezone.now().isoformat(), 'files': entries},
                indent=2,
            )
        )
        archive_path = work / 'snapshot.tar.gz'
        with tarfile.open(archive_path, 'w:gz') as archive:
            for path in [*files, work / 'manifest.json']:
                info = archive.gettarinfo(str(path), arcname=path.relative_to(work).as_posix())
                info.uid = info.gid = 0
                info.uname = info.gname = ''
                info.mode = 0o600
                with path.open('rb') as stream:
                    archive.addfile(info, stream)
        archive_path.chmod(0o600)
        # Exclusive publication prevents overwriting an archive created concurrently.
        os.link(archive_path, output)
    return output


def valid_name(name):
    path = PurePosixPath(name)
    return (
        str(path) == name
        and not path.is_absolute()
        and '..' not in path.parts
        and '\\' not in name
        and (
            name in {'manifest.json', 'db.sqlite3'}
            or len(path.parts) > 1
            and path.parts[0] in {'private', 'legacy'}
        )
    )


def restore_local(archive_path, destination):
    destination = Path(destination).absolute()
    if destination.exists() or destination.is_symlink():
        raise CommandError('Restore requires a new directory; existing data is never overwritten.')
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Reserve the new directory exclusively; its contents appear only after validation.
    destination.mkdir(mode=0o700)
    completed = False
    try:
        with tempfile.TemporaryDirectory(
            prefix='.famscribe-restore-', dir=destination
        ) as directory:
            work = Path(directory)
            with tarfile.open(archive_path, 'r:gz') as archive:
                members = {}
                total = 0
                for member in archive:
                    total += member.size
                    if (
                        not member.isfile()
                        or not valid_name(member.name)
                        or member.name in members
                        or len(members) >= 100001
                        or total > MAX_BYTES + 16 * 1024**2
                    ):
                        raise CommandError('Unsafe or oversized backup archive.')
                    members[member.name] = member
                manifest_member = members.get('manifest.json')
                if manifest_member is None or manifest_member.size > 16 * 1024**2:
                    raise CommandError('Backup manifest is missing or oversized.')
                with archive.extractfile(manifest_member) as stream:
                    manifest = json.load(stream)
                entries = manifest.get('files')
                if (
                    manifest.get('format') != FORMAT
                    or not isinstance(entries, dict)
                    or 'db.sqlite3' not in entries
                    or set(entries) != set(members) - {'manifest.json'}
                ):
                    raise CommandError('Backup manifest does not match the archive.')
                for name, metadata in entries.items():
                    if (
                        not isinstance(metadata, dict)
                        or metadata.get('bytes') != members[name].size
                    ):
                        raise CommandError('Backup size does not match its manifest.')
                    path = work / name
                    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                    with (
                        os.fdopen(fd, 'wb') as target,
                        archive.extractfile(members[name]) as stream,
                    ):
                        shutil.copyfileobj(stream, target)
                    if digest(path) != metadata.get('sha256'):
                        raise CommandError('Backup checksum verification failed.')
                check_database(work / 'db.sqlite3')
                (work / 'manifest.json').write_text(json.dumps(manifest, indent=2))
                (work / 'manifest.json').chmod(0o600)
                (work / 'private').mkdir(exist_ok=True, mode=0o700)
                (work / 'legacy').mkdir(exist_ok=True, mode=0o700)
                for path in work.iterdir():
                    path.rename(destination / path.name)
            completed = True
    except (
        OSError,
        ValueError,
        TypeError,
        AttributeError,
        tarfile.TarError,
        sqlite3.DatabaseError,
    ) as error:
        raise CommandError('Backup could not be restored safely.') from error
    finally:
        if not completed:
            shutil.rmtree(destination)
    return destination
