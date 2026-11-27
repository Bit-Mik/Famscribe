#!/usr/bin/env python3
"""Disposable browser test server. Fake providers are installed in this process only."""

import hashlib
import json
import os
import signal
import sys
import tempfile
import time
import uuid
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
FIXTURE = ROOT / '.local/e2e-fixture.json'


class TestActorMiddleware:
    """Separate browser actors' rate-limit buckets in this disposable server only."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        actor = request.headers.get('X-Famscribe-Test-Actor', '')
        if actor:
            address = hashlib.sha256(actor.encode()).digest()[:3]
            request.META['REMOTE_ADDR'] = '127.' + '.'.join(str(value) for value in address)
        return self.get_response(request)


def serve():
    directory = ROOT / '.local/e2e'
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.TemporaryDirectory(prefix='run-', dir=directory) as temporary:
        root = Path(temporary)
        (root / '.famscribe-demo').write_text('Disposable browser fixtures\n')
        os.environ.update(
            DJANGO_SETTINGS_MODULE='famscribe_project.settings_demo',
            FAMSCRIBE_DEMO_ROOT=str(root),
            FAMSCRIBE_DEMO_URL='http://127.0.0.1:8091',
        )
        import django

        django.setup()
        from django.conf import settings
        from django.contrib.auth.models import User
        from django.core.management import call_command
        from django.utils import timezone

        from apps.accounts.models import BankAccount, Creator
        from apps.common.demo import seed_demo
        from apps.content.models import Post
        from apps.payments.gateway import GatewayUnavailable, RazorpayGateway
        from apps.products.models import DigitalProduct, MembershipTier

        settings.RAZORPAY_KEY_ID = 'rzp_test_browser_only'
        settings.RAZORPAY_KEY_SECRET = 'browser-only-no-provider-secret'
        settings.RAZORPAY_WEBHOOK_SECRET = 'browser-only-no-provider-webhook'
        settings.GOOGLE_CLIENT_ID = 'browser-only-client'
        settings.GOOGLE_CLIENT_SECRET = 'browser-only-secret'
        if os.environ.get('FAMSCRIBE_E2E_AUTH0') == '1':
            settings.AUTH0_DOMAIN = 'browser-fixture.auth0.com'
            settings.AUTH0_CLIENT_ID = 'browser-auth0-client'
            settings.AUTH0_CLIENT_SECRET = 'browser-auth0-secret'
        settings.MIDDLEWARE = ['scripts.e2e_server.TestActorMiddleware', *settings.MIDDLEWARE]
        call_command('migrate', verbosity=0, interactive=False)
        credentials = seed_demo()
        creator = Creator.objects.get(slug='demo-creator')
        # Simulated KYC status exists only in this disposable database; no real ID/bank data.
        creator.kyc_status = Creator.KycStatus.VERIFIED
        creator.chat_price_in_paise = 9900
        creator.save(update_fields=['kyc_status', 'chat_price_in_paise'])
        # Operator and bank-review creators exist only in this disposable browser database.
        operator_credentials = {
            'username': 'browser-bank-operator',
            'password': 'Browser review operator 2026!',
        }
        operator_user = User.objects.create_superuser(
            email='bank-operator@example.test', **operator_credentials
        )
        bank_creators = {}
        review_creators = {}
        setup_creators = {}
        for device in ('desktop', 'mobile'):
            login = {'username': f'bank-review-{device}', 'password': 'Browser bank creator 2026!'}
            user = User.objects.create_user(email=f'bank-{device}@example.test', **login)
            Creator.objects.create(
                user=user, slug=login['username'], kyc_status=Creator.KycStatus.VERIFIED
            )
            bank_creators[device] = login
            review_login = {
                'username': f'identity-review-{device}',
                'password': 'Browser identity creator 2026!',
            }
            review_user = User.objects.create_user(
                email=f'identity-{device}@example.test', **review_login
            )
            Creator.objects.create(
                user=review_user,
                slug=review_login['username'],
                kyc_id_type='passport',
                kyc_id_number='SAMPLE-ONLY',
                kyc_id_document='sample/identity.pdf',
            )
            review_creators[device] = review_login
            setup_creators[device] = {}
            for state in ('ready', 'check_pending'):
                setup_login = {
                    'username': f'setup-{state}-{device}',
                    'password': 'Browser setup creator 2026!',
                }
                setup_user = User.objects.create_user(
                    email=f'setup-{state}-{device}@example.test', **setup_login
                )
                setup_creator = Creator.objects.create(
                    user=setup_user,
                    slug=setup_login['username'],
                    bio='Disposable creator setup fixture.',
                    kyc_status=Creator.KycStatus.VERIFIED,
                )
                # Bank approvals and provider identities exist only in this test database.
                BankAccount.objects.create(
                    creator=setup_creator,
                    account_holder_name='BROWSER SETUP CREATOR',
                    account_number='12345678901',
                    ifsc_code='HDFC0000001',
                    review_status=BankAccount.ReviewStatus.APPROVED,
                    reviewed_at=timezone.now(),
                    reviewed_by=operator_user,
                    is_verified=state == 'ready',
                    fund_account_id=f'fa_browser_{device}' if state == 'ready' else '',
                )
                setup_creators[device][state] = setup_login
        products = {
            p.title: {'id': p.pk, 'file': p.digital_file.name} for p in DigitalProduct.objects.all()
        }
        fixture = {
            'root': str(root),
            'emails': str(root / 'emails'),
            'credentials': json.loads(credentials.read_text()),
            'bank_operator': operator_credentials,
            'bank_creators': bank_creators,
            'review_creators': review_creators,
            'setup_creators': setup_creators,
            'products': products,
            'tiers': {t.title: t.pk for t in MembershipTier.objects.all()},
            'posts': {p.title: p.pk for p in Post.objects.all()},
        }
        fd = os.open(FIXTURE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w') as stream:
            json.dump(fixture, stream)
        orders = {}

        def fake_request(self, method, path, data=None, idempotency_key=None):
            if method == 'POST' and path == 'orders':
                order = {
                    'id': 'order_browser_' + uuid.uuid4().hex,
                    'amount': data['amount'],
                    'currency': 'INR',
                }
                orders[order['id']] = order
                return order
            if method == 'GET' and path.startswith('payments/') and '/transfers' not in path:
                payment_id = path.removeprefix('payments/')
                status = 'authorized' if payment_id.startswith('authorized_') else 'captured'
                order_id = payment_id.removeprefix('authorized_').removeprefix('pay_')
                order = orders.get(order_id)
                if order:
                    order['state'] = status
                    return {
                        'id': payment_id,
                        'order_id': order_id,
                        'amount': order['amount'],
                        'currency': 'INR',
                        'status': status,
                        'amount_refunded': 0,
                        'created_at': int(time.time()),
                    }
            if method == 'GET' and path.startswith('orders/') and '/payments?' in path:
                order_id = path.split('/')[1]
                order = orders.get(order_id)
                if order:
                    return {
                        'items': [
                            {
                                'id': 'pay_' + order_id,
                                'order_id': order_id,
                                'amount': order['amount'],
                                'currency': 'INR',
                                'status': order.get('state', 'captured'),
                                'amount_refunded': 0,
                                'created_at': int(time.time()),
                            }
                        ],
                        'count': 1,
                    }
            if method == 'GET' and '/transfers?' in path:
                return {'items': [], 'count': 0}
            raise GatewayUnavailable('No browser fixture for this provider operation.')

        def terminate(*args):
            raise SystemExit(0)

        def fake_google(code, flow):
            if not code.startswith('browser-') or not code.endswith('@example.test'):
                raise ValueError('No Google browser fixture.')
            return {
                'subject': code,
                'email': code,
                'email_authoritative': code.startswith('browser-authoritative-'),
            }

        def fake_auth0(code, flow):
            if not code.startswith('browser-auth0-') or not code.endswith('@example.test'):
                raise ValueError('No Auth0 browser fixture.')
            return {
                'issuer': 'https://browser-fixture.auth0.com/',
                'subject': 'google-oauth2|' + code,
                'email': code,
            }

        signal.signal(signal.SIGTERM, terminate)
        try:
            with (
                patch.object(RazorpayGateway, 'request', fake_request),
                patch('apps.accounts.authentication.google.exchange_code', fake_google),
                patch('apps.accounts.authentication.auth0.exchange_code', fake_auth0),
                patch(
                    'requests.request',
                    side_effect=AssertionError('External HTTP disabled in browser tests.'),
                ),
            ):
                # File-based auth emails remain available to the harness, without tokens in command logs.
                from django.core.servers.basehttp import WSGIRequestHandler

                WSGIRequestHandler.log_message = lambda *args: None
                call_command('runserver', '127.0.0.1:8091', use_reloader=False)
        finally:
            FIXTURE.unlink(missing_ok=True)


if __name__ == '__main__':
    serve()
