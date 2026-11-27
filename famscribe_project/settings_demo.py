"""Local sample data, independent of project credentials, uploads and database."""

import os
import secrets
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

_project = Path(__file__).resolve().parent.parent
_demo = Path(os.environ.get('FAMSCRIBE_DEMO_ROOT', _project / '.local' / 'demo')).resolve()
if _demo == _project or not (_demo / '.famscribe-demo').is_file():
    raise ImproperlyConfigured(
        'Prepare an isolated demo directory with scripts/dev.py before using these settings.'
    )
if any(
    (_demo / name).is_symlink()
    for name in ('.famscribe-demo', '.secret', 'db.sqlite3', 'emails', 'private', 'legacy', 'media')
):
    raise ImproperlyConfigured('Demo data and storage paths must not be symlinks.')
_secret = _demo / '.secret'
if not _secret.exists():
    fd = os.open(_secret, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as stream:
        stream.write(secrets.token_urlsafe(64))
_razorpay_enabled = os.environ.get('FAMSCRIBE_DEMO_RAZORPAY_ENABLED') == '1'
if _razorpay_enabled and (
    not os.environ.get('RAZORPAY_KEY_ID', '').startswith('rzp_test_')
    or not os.environ.get('RAZORPAY_KEY_SECRET')
):
    raise ImproperlyConfigured('The demo requires Razorpay test checkout credentials.')
os.environ.update(
    APP_ENV='development',
    LOAD_DOTENV='False',
    DEBUG='True',
    SECRET_KEY=_secret.read_text().strip(),
    DB_ENGINE='',
    DATABASE_URL='',
    SQLITE_PATH=str(_demo / 'db.sqlite3'),
    USE_CLOUD_STORAGE='False',
    PAYOUTS_ENABLED='False',
    TRUST_PROXY='False',
    ALLOWED_HOSTS='localhost,127.0.0.1',
    PUBLIC_BASE_URL=os.environ.get('FAMSCRIBE_DEMO_URL', 'http://127.0.0.1:8080'),
    EMAIL_BACKEND='django.core.mail.backends.filebased.EmailBackend',
    REDIS_URL='',
    AUTH0_DOMAIN=os.environ.get('AUTH0_DOMAIN', '')
    if os.environ.get('FAMSCRIBE_DEMO_AUTH0_ENABLED') == '1'
    else '',
    AUTH0_CLIENT_ID=os.environ.get('AUTH0_CLIENT_ID', '')
    if os.environ.get('FAMSCRIBE_DEMO_AUTH0_ENABLED') == '1'
    else '',
    AUTH0_CLIENT_SECRET=os.environ.get('AUTH0_CLIENT_SECRET', '')
    if os.environ.get('FAMSCRIBE_DEMO_AUTH0_ENABLED') == '1'
    else '',
    GOOGLE_CLIENT_ID=os.environ.get('GOOGLE_CLIENT_ID', '')
    if os.environ.get('FAMSCRIBE_DEMO_GOOGLE_ENABLED') == '1'
    else '',
    GOOGLE_CLIENT_SECRET=os.environ.get('GOOGLE_CLIENT_SECRET', '')
    if os.environ.get('FAMSCRIBE_DEMO_GOOGLE_ENABLED') == '1'
    else '',
    RAZORPAY_KEY_ID=os.environ.get('RAZORPAY_KEY_ID', '') if _razorpay_enabled else '',
    RAZORPAY_KEY_SECRET=os.environ.get('RAZORPAY_KEY_SECRET', '') if _razorpay_enabled else '',
    RAZORPAY_WEBHOOK_SECRET=os.environ.get('RAZORPAY_WEBHOOK_SECRET', '')
    if _razorpay_enabled
    else '',
    RAZORPAY_ROUTE_ENABLED='False',
    RAZORPAY_X_KEY_ID='',
    RAZORPAY_X_KEY_SECRET='',
    RAZORPAY_X_ACCOUNT_NUMBER='',
    RAZORPAY_X_WEBHOOK_SECRET='',
)
from .settings import *  # noqa: F401,F403,E402

IS_DEMO = True
WALLET_ENABLED = True
DEMO_ROOT = _demo
EMAIL_FILE_PATH = _demo / 'emails'
EMAIL_FILE_PATH.mkdir(exist_ok=True, mode=0o700)
MEDIA_ROOT = _demo / 'media'
LEGACY_MEDIA_ROOT = _demo / 'legacy'
PRIVATE_MEDIA_ROOT = _demo / 'private'
STORAGES = {
    'default': {'BACKEND': 'apps.common.storage.PrivateFileSystemStorage'},
    'staticfiles': {'BACKEND': 'apps.common.storage.DevelopmentStaticFilesStorage'},
}
