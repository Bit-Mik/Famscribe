import hashlib
import hmac
import json
from datetime import timedelta
from io import StringIO
from unittest.mock import patch
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.chat.models import ChatMessage
from apps.common.test_support import ProjectTestCase
from apps.payments import wallet
from apps.payments.models import Transaction, WalletEntry, WalletSubscription, WalletTopUp
from apps.payments.services import record_refund


@override_settings(WALLET_ENABLED=True, IS_DEMO=True)
class WalletTests(ProjectTestCase):
    def fund(self, amount=50000):
        self.signin()
        return wallet.start_topup(self.email, amount, uuid4(), demo=True)

    def expire(self, txn):
        txn.captured_at = timezone.now() - timedelta(days=31)
        txn.save(update_fields=['captured_at'])
        period = txn.membership_period
        period.starts_at = txn.captured_at
        period.expires_at = txn.captured_at + timedelta(days=30)
        period.save()
        WalletSubscription.objects.update(next_due_at=period.expires_at)

    def test_demo_credit_and_purchase_are_idempotent_and_cannot_fund_payouts(self):
        key = uuid4()
        self.signin()
        wallet.start_topup(self.email, 50000, key, demo=True)
        wallet.start_topup(self.email, 50000, key, demo=True)
        with self.assertRaises(ValidationError):
            wallet.start_topup(self.email, 10000, key, demo=True)
        key = uuid4()
        with patch('apps.payments.gateway.RazorpayGateway.request') as provider:
            txn = wallet.purchase(self.email, self.creator, key, tier=self.tier)['transaction']
            retry = wallet.purchase(self.email, self.creator, key, tier=self.tier)['transaction']
            provider.assert_not_called()
        self.assertEqual(txn.pk, retry.pk)
        self.assertEqual(wallet.wallet_for(self.email).balance_paise, 40100)
        self.assertEqual(WalletEntry.objects.count(), 2)
        self.assertFalse(txn.funds_reconciled)
        self.assertEqual(txn.payment_source, 'wallet')
        with self.assertRaises(ValidationError):
            wallet.purchase(self.email, self.creator, key, product=self.product)

    def test_insufficient_balance_and_price_changes_never_debit_or_deliver(self):
        self.fund(1000)
        with self.assertRaises(ValidationError):
            wallet.purchase(self.email, self.creator, uuid4(), message_body='Paid question')
        self.assertEqual(ChatMessage.objects.count(), 0)
        self.assertEqual(Transaction.objects.count(), 0)
        self.fund()
        with self.assertRaises(ValidationError):
            wallet.purchase(self.email, self.creator, uuid4(), tier=self.tier, expected_amount=1)
        self.assertEqual(Transaction.objects.count(), 0)

    def test_message_deducts_once_and_refunds_return_only_once(self):
        self.fund()
        key = uuid4()
        txn = wallet.purchase(self.email, self.creator, key, message_body='A wallet message')[
            'transaction'
        ]
        wallet.purchase(self.email, self.creator, key, message_body='A wallet message')
        self.assertEqual(ChatMessage.objects.filter(transaction=txn).count(), 1)
        record_refund(txn, 1000)
        record_refund(txn, 1000)
        record_refund(txn, txn.total_amount_paid)
        self.assertEqual(wallet.wallet_for(self.email).balance_paise, 50000)
        with self.assertRaises(ValidationError):
            wallet.purchase(self.email, self.creator, key, message_body='A wallet message')

    def test_opt_in_renewal_processes_once_and_cancellation_keeps_current_access(self):
        self.fund()
        txn = wallet.purchase(self.email, self.creator, uuid4(), tier=self.tier)['transaction']
        wallet.set_subscription(self.email, self.tier, True, self.tier.price_in_paise)
        sub = WalletSubscription.objects.get()
        output = StringIO()
        call_command('process_wallet_renewals', stdout=output)
        self.assertIn('Read-only', output.getvalue())
        self.expire(txn)
        self.assertTrue(wallet.renew_subscription(sub.pk))
        self.assertFalse(wallet.renew_subscription(sub.pk))
        self.assertEqual(wallet.wallet_for(self.email).balance_paise, 30200)
        current = Transaction.objects.order_by('-pk').first().membership_period
        self.assertEqual(current.access_status, 'Active')
        wallet.set_subscription(self.email, self.tier, False)
        current.refresh_from_db()
        self.assertIsNone(current.revoked_at)

    def test_insufficient_funds_and_higher_prices_stop_auto_renew(self):
        for change in ['balance', 'price']:
            self.fund(9900)
            txn = wallet.purchase(self.email, self.creator, uuid4(), tier=self.tier)['transaction']
            wallet.set_subscription(self.email, self.tier, True, self.tier.price_in_paise)
            self.expire(txn)
            if change == 'price':
                self.tier.price_in_paise += 100
                self.tier.save()
                self.fund()
            before = wallet.wallet_for(self.email).balance_paise
            sub = WalletSubscription.objects.get()
            self.assertFalse(wallet.renew_subscription(sub.pk))
            sub.refresh_from_db()
            self.assertFalse(sub.enabled)
            self.assertTrue(sub.message)
            self.assertEqual(wallet.wallet_for(self.email).balance_paise, before)

    def test_wallet_routes_require_owner_identity_csrf_and_explicit_consent(self):
        self.fund()
        response = self.client.post(
            reverse('payments:initiate_checkout'),
            data=json.dumps(
                {
                    'tier_id': self.tier.pk,
                    'payment_method': 'wallet',
                    'request_key': str(uuid4()),
                    'expected_amount': self.tier.price_in_paise,
                }
            ),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['paid_with_wallet'])
        response = self.client.post(
            reverse('wallet:subscription', args=[self.tier.pk]), {'enabled': 'yes', 'price': 9900}
        )
        self.assertFalse(WalletSubscription.objects.exists())
        csrf = Client(enforce_csrf_checks=True)
        self.signin(client=csrf)
        self.assertEqual(
            csrf.post(reverse('wallet:home'), {'amount': 500, 'request_key': uuid4()}).status_code,
            403,
        )
        other = Client()
        self.signin('other@example.test', client=other)
        self.assertEqual(
            other.get(
                reverse('wallet:topup', args=[WalletTopUp.objects.first().reference])
            ).status_code,
            404,
        )
        with override_settings(WALLET_ENABLED=False), self.assertRaises(ValidationError):
            wallet.purchase(self.email, self.creator, uuid4(), tier=self.tier)


@override_settings(WALLET_ENABLED=True, IS_DEMO=False, RAZORPAY_KEY_ID='rzp_live_wallet_fixture')
class ProviderWalletTests(ProjectTestCase):
    def test_test_gateway_cannot_credit_a_real_wallet(self):
        topup, payment = self.funded()
        with override_settings(RAZORPAY_KEY_ID='rzp_test_fixture'):
            with self.assertRaisesMessage(
                ValidationError, 'Test payments cannot fund a real wallet'
            ):
                wallet.start_topup(self.email, 50000, uuid4())
            with self.assertRaisesMessage(
                ValidationError, 'Test payments cannot credit a real wallet'
            ):
                wallet.reconcile_topup(topup, payment)
        self.assertEqual(wallet.wallet_for(self.email).balance_paise, 0)

    def funded(self):
        self.signin()
        with patch(
            'apps.payments.gateway.RazorpayGateway.create_order',
            return_value={'id': 'order_wallet', 'amount': 50000, 'currency': 'INR'},
        ):
            topup = wallet.start_topup(self.email, 50000, uuid4())
        payment = {
            'id': 'pay_wallet',
            'order_id': 'order_wallet',
            'amount': 50000,
            'currency': 'INR',
            'status': 'captured',
            'amount_refunded': 0,
        }
        return topup, payment

    def test_only_matching_capture_credits_wallet_and_late_refunds_cannot_be_undone(self):
        topup, payment = self.funded()
        with patch('apps.payments.wallet.RazorpayGateway.fetch_payment') as fetch:
            call_command('reconcile_wallet_funding', stdout=StringIO())
            fetch.assert_not_called()
        with self.assertRaises(ValidationError):
            wallet.reconcile_topup(topup, {**payment, 'status': 'authorized'})
        with self.assertRaises(ValidationError):
            wallet.reconcile_topup(topup, {**payment, 'amount': 1})
        with self.assertRaises(ValidationError):
            wallet.reconcile_topup(topup, {**payment, 'status': 'refunded'})
        wallet.reconcile_topup(topup, payment)
        wallet.reconcile_topup(topup, payment)
        self.assertEqual(wallet.wallet_for(self.email).balance_paise, 50000)
        wallet.reconcile_topup(topup, {**payment, 'amount_refunded': 2000})
        wallet.reconcile_topup(topup, payment)
        self.assertEqual(wallet.wallet_for(self.email).balance_paise, 48000)
        with self.assertRaises(ValidationError):
            wallet.start_topup(self.email, 10000, uuid4(), demo=True)

    def test_multiple_funding_sources_and_refunded_purchase_survive_dispute_replay(self):
        first, payment = self.funded()
        wallet.reconcile_topup(first, payment)
        with patch(
            'apps.payments.gateway.RazorpayGateway.create_order',
            return_value={'id': 'order_second', 'amount': 10000, 'currency': 'INR'},
        ):
            second = wallet.start_topup(self.email, 10000, uuid4())
        other = {**payment, 'id': 'pay_second', 'order_id': 'order_second', 'amount': 10000}
        wallet.reconcile_topup(second, other)
        txns = [
            wallet.purchase(self.email, self.creator, uuid4(), product=self.product)['transaction']
            for _ in range(6)
        ]
        self.assertEqual(txns[-1].wallet_allocations.count(), 2)
        record_refund(txns[0], txns[0].total_amount_paid)
        wallet.reconcile_topup(first, payment, disputed=True)
        wallet.reconcile_topup(second, other, disputed=True)
        wallet.reconcile_topup(first, payment, disputed=False)
        txns[-1].refresh_from_db()
        self.assertEqual(txns[-1].status, 'disputed')
        self.assertFalse(txns[-1].funds_reconciled)
        wallet.reconcile_topup(second, other, disputed=False)
        txns[0].refresh_from_db()
        self.assertEqual(txns[0].status, 'refunded')
        txns[-1].refresh_from_db()
        self.assertEqual(txns[-1].status, 'successful')
        self.assertEqual(wallet.wallet_for(self.email).balance_paise, 10500)
        wallet.reconcile_topup(first, {**payment, 'amount_refunded': 50000, 'status': 'refunded'})
        txns[-1].refresh_from_db()
        self.assertFalse(txns[-1].funds_reconciled)
        self.assertEqual(wallet.wallet_for(self.email).balance_paise, -39500)

    def test_funding_dispute_blocks_allocated_purchase_and_restores_only_verified_win(self):
        topup, payment = self.funded()
        wallet.reconcile_topup(topup, payment)
        txn = wallet.purchase(self.email, self.creator, uuid4(), tier=self.tier)['transaction']
        self.assertTrue(txn.funds_reconciled)
        wallet.reconcile_topup(topup, payment, disputed=True)
        txn.refresh_from_db()
        self.assertEqual(txn.status, 'disputed')
        self.assertFalse(txn.funds_reconciled)
        self.assertEqual(wallet.wallet_for(self.email).balance_paise, -9900)
        wallet.reconcile_topup(topup, payment)
        txn.refresh_from_db()
        self.assertEqual(txn.status, 'disputed')
        wallet.reconcile_topup(topup, payment, disputed=False)
        txn.refresh_from_db()
        self.assertEqual(txn.status, 'successful')
        self.assertTrue(wallet.wallet_for(self.email).frozen)

    def test_callback_and_signed_webhook_credit_once_and_are_private(self):
        topup, payment = self.funded()
        signature = hmac.new(
            b'regression-secret', b'order_wallet|pay_wallet', hashlib.sha256
        ).hexdigest()
        data = {
            'razorpay_order_id': 'order_wallet',
            'razorpay_payment_id': 'pay_wallet',
            'razorpay_signature': signature,
        }
        with patch('apps.payments.gateway.RazorpayGateway.fetch_payment', return_value=payment):
            self.assertTrue(
                self.client.post(
                    reverse('payments:verify_payment'),
                    data=json.dumps(data),
                    content_type='application/json',
                ).json()['success']
            )
        payload = json.dumps(
            {'event': 'payment.captured', 'payload': {'payment': {'entity': payment}}}
        ).encode()
        signature = hmac.new(b'regression-webhook-secret', payload, hashlib.sha256).hexdigest()
        for _ in range(2):
            self.assertEqual(
                self.client.post(
                    reverse('payments:razorpay_webhook'),
                    data=payload,
                    content_type='application/json',
                    HTTP_X_RAZORPAY_SIGNATURE=signature,
                ).status_code,
                200,
            )
        self.assertEqual(WalletEntry.objects.count(), 1)
