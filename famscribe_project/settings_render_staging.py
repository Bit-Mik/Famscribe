"""An invite-only preview on Render's free Docker service."""

import os
import re

from django.core.exceptions import ImproperlyConfigured

_render_hostname = os.environ.get('RENDER_EXTERNAL_HOSTNAME', '')
if not re.fullmatch(r'[a-z0-9][a-z0-9-]*\.onrender\.com', _render_hostname):
    raise ImproperlyConfigured('Render staging requires its assigned onrender.com hostname.')

_staging_hostname = 'staging.famscribe.in'
STAGING_ACCESS_PASSWORD = os.environ.get('STAGING_ACCESS_PASSWORD', '')
if len(STAGING_ACCESS_PASSWORD) < 32:
    raise ImproperlyConfigured('Set a random STAGING_ACCESS_PASSWORD for Render staging.')

if not os.environ.get('DATABASE_URL', '').strip():
    raise ImproperlyConfigured('Set the isolated staging DATABASE_URL.')

_checkout_key = os.environ.get('RAZORPAY_KEY_ID', '').strip()
if _checkout_key and not _checkout_key.startswith('rzp_test_'):
    raise ImproperlyConfigured('Only Razorpay test credentials are supported on Render staging.')

os.environ.update(
    APP_ENV='production',
    TRUST_PROXY='True',
    ALLOWED_HOSTS=f'{_staging_hostname},{_render_hostname},127.0.0.1',
    PUBLIC_BASE_URL=f'https://{_staging_hostname}',
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    PAYOUTS_ENABLED='False',
    RAZORPAY_ROUTE_ENABLED='False',
)

from .settings import *  # noqa: E402,F401,F403

R2_BUDGET_LIMITS = {'bytes': 500_000_000, 'class_a': 50_000, 'class_b': 500_000}

MIDDLEWARE.insert(1, 'apps.common.http.StagingAccessMiddleware')
