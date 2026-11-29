import os

# Test databases use DB_* so an exported managed database URL stays isolated.
os.environ.update(DATABASE_URL='', USE_CLOUD_STORAGE='False')

from .settings import *  # noqa: F403,F401,E402

CACHE_PUBLIC_DISCOVERY = False
# The regression suite exercises production pricing unless a test overrides it.
MIN_PAID_PRICE_PAISE = 4900
ALLOWED_HOSTS = ['testserver', 'localhost', '127.0.0.1']
EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']
PAYOUTS_ENABLED = True
RAZORPAY_KEY_ID = 'rzp_test_regression'
RAZORPAY_KEY_SECRET = 'regression-secret'
RAZORPAY_WEBHOOK_SECRET = 'regression-webhook-secret'

RAZORPAY_X_KEY_ID = 'rzp_test_payout_regression'
RAZORPAY_X_KEY_SECRET = 'regression-payout-secret'
RAZORPAY_X_ACCOUNT_NUMBER = 'regression-account'
TEST_RUNNER = 'apps.common.test_runner.IsolatedTestRunner'
AUTH0_DOMAIN = AUTH0_CLIENT_ID = AUTH0_CLIENT_SECRET = ''
STORAGES = {
    'default': {'BACKEND': 'apps.common.storage.PrivateFileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}
if DATABASES['default']['ENGINE'].endswith('sqlite3'):
    DATABASES['default']['TEST'] = {'NAME': '/tmp/famscribe-regression.sqlite3'}

DATABASES['r2_budget'] = {
    **DATABASES['default'],
    'TEST': {'MIRROR': 'default'},
}
