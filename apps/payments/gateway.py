"""Bounded, fail-closed Razorpay adapters. All network calls are mockable."""

import hashlib
import hmac

import requests
from django.conf import settings


class GatewayUnavailable(Exception):
    pass


class GatewayRejected(GatewayUnavailable):
    pass


def is_test_mode():
    return getattr(settings, 'IS_DEMO', False) or settings.RAZORPAY_KEY_ID.startswith('rzp_test_')


def verify_signature(body, signature, secret):
    if not secret or not isinstance(signature, str):
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


class RazorpayGateway:
    def __init__(self, payouts=False):
        self.key_id = settings.RAZORPAY_X_KEY_ID if payouts else settings.RAZORPAY_KEY_ID
        self.key_secret = (
            settings.RAZORPAY_X_KEY_SECRET if payouts else settings.RAZORPAY_KEY_SECRET
        )

    def require_config(self):
        if (
            not self.key_id
            or not self.key_secret
            or self.key_id in {'test_key', 'rzp_test_dummy_key_id'}
            or self.key_secret in {'dummy_secret', 'test_secret'}
        ):
            raise GatewayUnavailable('Payment service is not configured.')

    def request(self, method, path, data=None, idempotency_key=None):
        self.require_config()
        headers = {'X-Payout-Idempotency': str(idempotency_key)} if idempotency_key else {}
        try:
            response = requests.request(
                method,
                'https://api.razorpay.com/v1/' + path,
                json=data,
                auth=(self.key_id, self.key_secret),
                headers=headers,
                timeout=(5, 20),
            )
            if 400 <= response.status_code < 500:
                raise GatewayRejected('The payment provider rejected the request.')
            response.raise_for_status()
            result = response.json()
            if not isinstance(result, dict):
                raise ValueError
            return result
        except (requests.RequestException, ValueError) as error:
            raise GatewayUnavailable(
                'Payment provider temporarily unavailable. Please try again.'
            ) from error

    def create_order(self, amount, receipt):
        return self.request(
            'POST', 'orders', {'amount': amount, 'currency': 'INR', 'receipt': receipt}
        )

    def fetch_payment(self, payment_id):
        from urllib.parse import quote

        return self.request('GET', 'payments/' + quote(payment_id, safe=''))

    def order_payments(self, order_id):
        from urllib.parse import quote

        return self.collection('orders/' + quote(order_id, safe='') + '/payments')

    def payment_transfers(self, payment_id):
        from urllib.parse import quote

        return self.collection('payments/' + quote(payment_id, safe='') + '/transfers')

    def collection(self, path):
        rows = []
        for skip in range(0, 10000, 100):
            result = self.request('GET', path + f'?count=100&skip={skip}')
            items = result.get('items')
            if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
                raise GatewayUnavailable('Invalid provider collection.')
            if result.get('count', len(items)) != len(items):
                raise GatewayUnavailable(
                    'Incomplete provider collection; reconcile before proceeding.'
                )
            rows.extend(items)
            if len(items) < 100:
                return rows
        raise GatewayUnavailable('Provider history exceeded the reconciliation limit.')

    def create_contact(self, name, email, reference):
        return self.request(
            'POST',
            'contacts',
            {'name': name, 'email': email, 'type': 'vendor', 'reference_id': reference},
        )

    def create_fund_account(self, contact_id, name, account_number, ifsc):
        return self.request(
            'POST',
            'fund_accounts',
            {
                'contact_id': contact_id,
                'account_type': 'bank_account',
                'bank_account': {'name': name, 'account_number': account_number, 'ifsc': ifsc},
            },
        )

    def validate_fund_account(self, fund_account_id):
        if not settings.RAZORPAY_X_ACCOUNT_NUMBER:
            raise GatewayUnavailable('Bank verification is not configured.')
        return self.request(
            'POST',
            'fund_accounts/validations',
            {
                'account_number': settings.RAZORPAY_X_ACCOUNT_NUMBER,
                'fund_account': {'id': fund_account_id},
                'amount': 100,
                'currency': 'INR',
                'notes': {'purpose': 'bank_verification'},
            },
        )

    def create_payout(self, payout):
        if not settings.RAZORPAY_X_ACCOUNT_NUMBER:
            raise GatewayUnavailable('Payout service is not configured.')
        return self.request(
            'POST',
            'payouts',
            {
                'account_number': settings.RAZORPAY_X_ACCOUNT_NUMBER,
                'fund_account_id': payout.fund_account_id,
                'amount': payout.amount_in_paise,
                'currency': 'INR',
                'mode': 'IMPS',
                'purpose': 'payout',
                'queue_if_low_balance': True,
                'reference_id': str(payout.reference_id),
                'narration': 'Famscribe creator payout',
            },
            idempotency_key=payout.reference_id,
        )
