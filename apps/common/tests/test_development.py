import io
import json
import logging
import sqlite3
import tarfile
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import OperationalError
from django.test import SimpleTestCase, TestCase, override_settings

from apps.accounts.models import Creator
from apps.common.backups import backup_local, digest, restore_local
from apps.common.demo import seed_demo
from apps.common.health import expected_migrations
from apps.common.logging import JsonFormatter
from apps.common.storage import DevelopmentStaticFilesStorage
from apps.payments.models import Transaction
from apps.products.models import DigitalProduct


class DevelopmentAssetTests(SimpleTestCase):
    def test_asset_url_changes_with_content_even_when_size_and_timestamp_do_not(self):
        import os

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'dashboard.css'
            path.write_text('old styles')
            timestamp = path.stat().st_mtime_ns
            with patch('apps.common.storage.finders.find', return_value=str(path)):
                storage = DevelopmentStaticFilesStorage()
                initial = storage.url('common/css/dashboard.css')
                self.assertEqual(storage.url('common/css/dashboard.css'), initial)
                path.write_text('new styles')
                os.utime(path, ns=(timestamp, timestamp))
                updated = storage.url('common/css/dashboard.css')
                self.assertNotEqual(updated, initial)
                self.assertIn('dashboard.css?v=', updated)

    def test_missing_local_asset_keeps_its_normal_url(self):
        with patch('apps.common.storage.finders.find', return_value=None):
            self.assertTrue(
                DevelopmentStaticFilesStorage().url('missing.css').endswith('missing.css')
            )


class HealthTests(TestCase):
    def test_readiness_and_liveness_are_minimal_uncached(self):
        with override_settings(FAMSCRIBE_DEV_INSTANCE='owned-instance', IS_PRODUCTION=False):
            response = self.client.get('/health/ready/')
            self.assertEqual(response.json(), {'status': 'ready'})
            self.assertEqual(response['Cache-Control'], 'no-store')
            self.assertEqual(response['X-Famscribe-Dev-Instance'], 'owned-instance')
        self.assertEqual(self.client.get('/health/live/').json(), {'status': 'alive'})

    def test_unavailable_database_does_not_leak_details(self):
        with patch(
            'apps.common.health.connection.cursor',
            side_effect=OperationalError('secret connection string'),
        ):
            response = self.client.get('/health/ready/')
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json(), {'status': 'unavailable'})
            self.assertEqual(self.client.get('/health/live/').status_code, 200)

    def test_missing_migration_is_not_ready(self):
        with patch('apps.common.health.MigrationRecorder.applied_migrations', return_value={}):
            self.assertTrue(expected_migrations())
            self.assertEqual(self.client.get('/health/ready/').status_code, 503)

    @override_settings(
        IS_PRODUCTION=True, FAMSCRIBE_DEV_INSTANCE='do-not-expose', SECURE_SSL_REDIRECT=True
    )
    def test_only_health_paths_bypass_https_redirect(self):
        response = self.client.get('/health/ready/')
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('X-Famscribe-Dev-Instance', response)
        self.assertEqual(self.client.get('/').status_code, 301)


class LoggingTests(SimpleTestCase):
    def test_structured_error_excludes_exception_values_and_request_body(self):
        try:
            raise RuntimeError('private credential value')
        except RuntimeError:
            import sys

            record = logging.LogRecord(
                'apps.payments.views',
                logging.ERROR,
                __file__,
                1,
                'Gateway event processing failed',
                (),
                sys.exc_info(),
            )
        record.request = {'body': 'private identity document'}
        output = JsonFormatter().format(record)
        self.assertEqual(json.loads(output)['exception'], 'RuntimeError')
        self.assertNotIn('private credential value', output)
        self.assertNotIn('private identity document', output)


class DemoTests(TestCase):
    def test_project_database_cannot_be_seeded(self):
        with self.assertRaisesMessage(CommandError, 'isolated demo database'):
            call_command('seed_demo')
        self.assertEqual(Creator.objects.count(), 0)

    def test_seed_preserves_edits_password_and_does_not_fabricate_payments(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch('apps.common.demo.demo_directory', return_value=Path(directory)),
        ):
            credentials = seed_demo()
            account = json.loads(credentials.read_text())['creator']
            creator = Creator.objects.get()
            self.assertTrue(creator.user.check_password(account['password']))
            self.assertEqual(credentials.stat().st_mode & 0o777, 0o600)
            creator.bio = 'My edited profile'
            creator.save()
            product = DigitalProduct.objects.first()
            product.title = 'Edited download'
            product.save()
            before = creator.user.password
            self.assertEqual(seed_demo(), credentials)
            creator.refresh_from_db()
            product.refresh_from_db()
            self.assertEqual(creator.bio, 'My edited profile')
            self.assertEqual(product.title, 'Edited download')
            self.assertEqual(creator.user.password, before)
            self.assertEqual(Transaction.objects.count(), 0)
            self.assertFalse(creator.is_kyc_verified)
            self.assertEqual(DigitalProduct.objects.count(), 2)


class BackupTests(SimpleTestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.database = self.root / 'source.sqlite3'
        with sqlite3.connect(self.database) as database:
            database.execute('CREATE TABLE example (id INTEGER PRIMARY KEY, value TEXT)')
            database.execute('INSERT INTO example VALUES (1, ?)', ['preserved'])
        self.private = self.root / 'private'
        self.legacy = self.root / 'legacy'
        self.private.mkdir()
        self.legacy.mkdir()
        (self.private / 'download.zip').write_bytes(b'private bytes')
        (self.legacy / 'cover.webp').write_bytes(b'legacy bytes')
        # These helpers open their own read-only SQLite connection, never Django's DB.
        self.isolation = override_settings(
            DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': self.database}},
            PRIVATE_MEDIA_ROOT=self.private,
            LEGACY_MEDIA_ROOT=self.legacy,
            USE_CLOUD_STORAGE=False,
        )
        self.isolation.enable()
        self.addCleanup(self.isolation.disable)

    def test_round_trip_database_and_both_upload_roots(self):
        output = backup_local(self.root / 'backup.tar.gz')
        destination = restore_local(output, self.root / 'restored')
        with sqlite3.connect(destination / 'db.sqlite3') as database:
            self.assertEqual(
                database.execute('SELECT value FROM example').fetchone(), ('preserved',)
            )
        self.assertEqual(
            digest(self.private / 'download.zip'), digest(destination / 'private/download.zip')
        )
        self.assertEqual(
            digest(self.legacy / 'cover.webp'), digest(destination / 'legacy/cover.webp')
        )
        self.assertEqual(output.stat().st_mode & 0o777, 0o600)
        self.assertEqual((destination / 'db.sqlite3').stat().st_mode & 0o777, 0o600)
        self.assertEqual(destination.stat().st_mode & 0o777, 0o700)
        with self.assertRaises(CommandError):
            restore_local(output, destination)
        with self.assertRaises(CommandError):
            backup_local(output)

    def test_cloud_or_postgresql_backup_is_refused(self):
        with override_settings(USE_CLOUD_STORAGE=True), self.assertRaises(CommandError):
            backup_local(self.root / 'cloud.tar.gz')
        with (
            override_settings(DATABASES={'default': {'ENGINE': 'django.db.backends.postgresql'}}),
            self.assertRaises(CommandError),
        ):
            backup_local(self.root / 'pg.tar.gz')

    def test_upload_symlink_is_refused(self):
        (self.private / 'escape').symlink_to(self.database)
        with self.assertRaises(CommandError):
            backup_local(self.root / 'backup.tar.gz')
        self.assertFalse((self.root / 'backup.tar.gz').exists())

    def malicious_archive(self, members):
        output = self.root / 'bad.tar.gz'
        with tarfile.open(output, 'w:gz') as archive:
            for member, data in members:
                archive.addfile(member, io.BytesIO(data))
        return output

    def test_traversal_links_and_duplicates_are_refused(self):
        for name, kind in [
            ('../escape', tarfile.REGTYPE),
            ('private/link', tarfile.SYMTYPE),
            ('db.sqlite3', tarfile.LNKTYPE),
        ]:
            member = tarfile.TarInfo(name)
            member.type = kind
            member.linkname = '/etc/passwd'
            output = self.malicious_archive([(member, b'')])
            with self.assertRaises(CommandError):
                restore_local(output, self.root / 'restored')
            self.assertFalse((self.root / 'restored').exists())
        output = self.malicious_archive([(tarfile.TarInfo('db.sqlite3'), b'')] * 2)
        with self.assertRaises(CommandError):
            restore_local(output, self.root / 'restored')

    def test_checksum_corruption_is_refused(self):
        output = backup_local(self.root / 'valid.tar.gz')
        with tarfile.open(output, 'r:gz') as archive:
            members = [(item, archive.extractfile(item).read()) for item in archive]
        changed = []
        for member, data in members:
            if member.name == 'private/download.zip':
                data = b'changed bytes'
                member.size = len(data)
            changed.append((member, data))
        with self.assertRaises(CommandError):
            restore_local(self.malicious_archive(changed), self.root / 'restored')
        self.assertFalse((self.root / 'restored').exists())
