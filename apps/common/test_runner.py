"""Tests use disposable uploads and prohibit all outgoing gateway HTTP calls."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import override_settings
from django.test.runner import DiscoverRunner


class IsolatedTestRunner(DiscoverRunner):
    def setup_test_environment(self, **kwargs):
        self.directory = TemporaryDirectory(prefix='famscribe-tests-')
        root = Path(self.directory.name)
        (root / 'static').mkdir()
        self.isolation = override_settings(
            MEDIA_ROOT=root / 'public',
            PRIVATE_MEDIA_ROOT=root / 'private',
            LEGACY_MEDIA_ROOT=root / 'legacy',
            STATIC_ROOT=root / 'static',
            STORAGES={
                'default': {'BACKEND': 'apps.common.storage.PrivateFileSystemStorage'},
                'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
            },
            EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
            PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
            ALLOWED_HOSTS=['testserver', 'localhost', '127.0.0.1'],
            PAYOUTS_ENABLED=True,
            RAZORPAY_KEY_ID='rzp_test_regression',
            RAZORPAY_KEY_SECRET='regression-secret',
            RAZORPAY_WEBHOOK_SECRET='regression-webhook-secret',
            RAZORPAY_X_KEY_ID='rzp_test_payout_regression',
            RAZORPAY_X_KEY_SECRET='regression-payout-secret',
            RAZORPAY_X_ACCOUNT_NUMBER='regression-account',
        )
        self.isolation.enable()
        from django.db import connections

        self.test_database_names = {}
        for alias in connections:
            config = connections[alias].settings_dict
            if config['ENGINE'].endswith('sqlite3'):
                self.test_database_names[alias] = config['TEST'].get('NAME')
                config['TEST']['NAME'] = str(root / (alias + '.sqlite3'))
        self.network = patch(
            'requests.request',
            side_effect=AssertionError('Live HTTP is disabled in tests. Mock the gateway adapter.'),
        )
        self.network.start()
        super().setup_test_environment(**kwargs)

    def teardown_test_environment(self, **kwargs):
        super().teardown_test_environment(**kwargs)
        self.network.stop()
        self.isolation.disable()
        from django.db import connections

        for alias, name in self.test_database_names.items():
            connections[alias].settings_dict['TEST']['NAME'] = name
        self.directory.cleanup()
