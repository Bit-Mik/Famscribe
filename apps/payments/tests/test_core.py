import hashlib
import hmac
import json
from datetime import timedelta
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from apps.analytics.services import get_payout_balance
from apps.common.test_support import ProjectTestCase
from apps.payments.gateway import GatewayUnavailable
from apps.payments.models import GatewayEvent, MembershipPeriod, Transaction
from apps.payments.services import (
    active_memberships,
    calculate_fees,
    create_checkout_transaction,
    process_successful_payment,
    record_refund,
)


@override_settings(RAZORPAY_KEY_ID='rzp_live_ledger_fixture', RAZORPAY_ROUTE_ENABLED=False)
class PaymentsTests(ProjectTestCase):
    # Synthetic live-mode fixtures exercise earnings; the test runner blocks all provider HTTP.
    def test_standard_capture_does_not_require_route_activation(self):
        txn = self.txn(gateway_transaction_id='order_standard', tier=self.tier)
        with patch(
            'apps.payments.gateway.RazorpayGateway.payment_transfers',
            side_effect=GatewayUnavailable('Route is not activated.'),
        ) as transfers:
            process_successful_payment(txn.gateway_transaction_id, self.payment(txn))
        transfers.assert_not_called()
        self.assertTrue(active_memberships(self.email).exists())
        self.assertEqual(get_payout_balance(self.creator)['available_balance_paise'], 8415)

    @override_settings(RAZORPAY_KEY_ID='rzp_test_fixture')
    def test_test_payment_unlocks_content_without_payable_earnings(self):
        with patch(
            'apps.payments.gateway.RazorpayGateway.create_order',
            return_value={'id': 'order_test', 'amount': 9900, 'currency': 'INR'},
        ):
            txn = create_checkout_transaction(self.creator, self.email, tier=self.tier)[
                'transaction'
            ]
        self.assertTrue(txn.is_test_payment)
        process_successful_payment(txn.gateway_transaction_id, self.payment(txn))
        txn.refresh_from_db()
        self.assertFalse(txn.funds_reconciled)
        self.assertTrue(active_memberships(self.email).exists())
        self.assertEqual(get_payout_balance(self.creator)['available_balance_paise'], 0)
        with self.settings(RAZORPAY_KEY_ID='rzp_live_fixture'):
            process_successful_payment(txn.gateway_transaction_id, self.payment(txn))
        txn.refresh_from_db()
        self.assertTrue(txn.is_test_payment)
        self.assertFalse(txn.funds_reconciled)
        self.assertEqual(get_payout_balance(self.creator)['available_balance_paise'], 0)

    @override_settings(IS_DEMO=True)
    def test_demo_capture_is_never_payable(self):
        txn = self.txn(gateway_transaction_id='order_demo', tier=self.tier)
        process_successful_payment(txn.gateway_transaction_id, self.payment(txn))
        txn.refresh_from_db()
        self.assertTrue(txn.is_test_payment)
        self.assertFalse(txn.funds_reconciled)
        self.assertTrue(active_memberships(self.email).exists())

    def test_disabled_route_preserves_existing_transfer_deduction(self):
        txn = self.txn(gateway_transaction_id='order_legacy', transferred_amount=8415)
        process_successful_payment(txn.gateway_transaction_id, self.payment(txn))
        txn.refresh_from_db()
        self.assertEqual(txn.transferred_amount, 8415)
        self.assertEqual(get_payout_balance(self.creator)['available_balance_paise'], 0)

    @override_settings(RAZORPAY_ROUTE_ENABLED=True)
    def test_route_capture_fails_closed_on_unavailable_transfers(self):
        txn = self.txn(gateway_transaction_id='order_route', tier=self.tier)
        with (
            patch(
                'apps.payments.gateway.RazorpayGateway.payment_transfers',
                side_effect=GatewayUnavailable('Incomplete history.'),
            ),
            self.assertRaises(GatewayUnavailable),
        ):
            process_successful_payment(txn.gateway_transaction_id, self.payment(txn))
        txn.refresh_from_db()
        self.assertIsNone(txn.captured_at)
        self.assertFalse(txn.funds_reconciled)
        self.assertFalse(active_memberships(self.email).exists())

    @override_settings(RAZORPAY_KEY_ID='rzp_test_fixture')
    def test_checkout_response_exposes_test_mode_and_never_secrets(self):
        self.signin()
        with patch(
            'apps.payments.gateway.RazorpayGateway.create_order',
            return_value={'id': 'order_public', 'amount': 9900, 'currency': 'INR'},
        ):
            response = self.client.post(
                reverse('payments:initiate_checkout'), {'product_id': self.product.pk}
            )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['is_test_payment'])
        self.assertEqual(response.json()['razorpay_key_id'], 'rzp_test_fixture')
        self.assertNotContains(response, 'regression-secret')
        self.assertNotContains(response, 'RAZORPAY_KEY_SECRET')

    def webhook(self, event, payload, signature=True, event_id='event_fixture', url=None):
        body = json.dumps({'event': event, 'payload': payload})
        sig = (
            hmac.new(b'regression-webhook-secret', body.encode(), hashlib.sha256).hexdigest()
            if signature
            else 'bad'
        )
        return self.client.post(
            url or reverse('payments:razorpay_webhook'),
            body,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE=sig,
            HTTP_X_RAZORPAY_EVENT_ID=event_id,
        )

    def test_integer_fee_split(self):
        self.assertEqual(calculate_fees(49900), {'platform_fee': 7485, 'creator_earnings': 42415})
        for value in [0, -1, 1.5]:
            with self.assertRaises(ValueError):
                calculate_fees(value)

    def test_checkout_requires_verified_identity(self):
        self.assertEqual(
            self.client.post(
                reverse('payments:initiate_checkout'), {'product_id': self.product.pk}
            ).status_code,
            401,
        )

    def test_free_checkout_normalizes_email_and_grants_finite_access(self):
        self.tier.price_in_paise = 0
        self.tier.save()
        txn = create_checkout_transaction(self.creator, ' FAN@EXAMPLE.COM ', tier=self.tier)[
            'transaction'
        ]
        self.assertEqual(txn.buyer_email, self.email)
        self.assertTrue(txn.funds_reconciled)
        self.assertEqual(
            txn.membership_period.expires_at - txn.membership_period.starts_at, timedelta(days=30)
        )

    def test_checkout_creates_order_without_transfers(self):
        self.signin()
        with patch(
            'apps.payments.gateway.RazorpayGateway.create_order',
            return_value={'id': 'order_checkout', 'amount': 9900, 'currency': 'INR'},
        ) as create:
            response = self.client.post(
                reverse('payments:initiate_checkout'),
                {'product_id': self.product.pk, 'buyer_email': 'victim@example.com'},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Transaction.objects.get().buyer_email, self.email)
        self.assertEqual(Transaction.objects.get().status, 'pending')
        self.assertEqual(len(create.call_args.args), 2)

    def test_order_failure_leaves_failed_record(self):
        with patch(
            'apps.payments.gateway.RazorpayGateway.create_order', side_effect=GatewayUnavailable
        ):
            with self.assertRaises(GatewayUnavailable):
                create_checkout_transaction(self.creator, self.email, product=self.product)
        self.assertEqual(Transaction.objects.get().status, 'failed')

    def test_unverified_creator_cannot_accept_paid_checkout(self):
        self.creator.kyc_status = 'pending'
        with self.assertRaises(ValidationError):
            create_checkout_transaction(self.creator, self.email, tier=self.tier)

    def test_dummy_config_fails_closed_even_without_debug(self):
        with self.settings(DEBUG=False, RAZORPAY_KEY_ID='rzp_test_dummy_key_id'):
            with self.assertRaises(GatewayUnavailable):
                create_checkout_transaction(self.creator, self.email, tier=self.tier)
        self.assertEqual(Transaction.objects.count(), 0)

    def test_invalid_browser_signature_cannot_capture(self):
        self.signin()
        txn = self.txn(gateway_transaction_id='order_bad', product=self.product)
        response = self.client.post(
            reverse('payments:verify_payment'),
            {
                'razorpay_order_id': 'order_bad',
                'razorpay_payment_id': 'pay_bad',
                'razorpay_signature': 'invalid',
            },
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)
        txn.refresh_from_db()
        self.assertIsNone(txn.captured_at)

    def test_browser_capture_verification_and_authorized_pending(self):
        self.signin()
        txn = self.txn(gateway_transaction_id='order_valid', tier=self.tier)
        payment = self.payment(txn)
        body = {
            'razorpay_order_id': txn.gateway_transaction_id,
            'razorpay_payment_id': payment['id'],
        }
        body['razorpay_signature'] = hmac.new(
            b'regression-secret',
            f'{txn.gateway_transaction_id}|{payment["id"]}'.encode(),
            hashlib.sha256,
        ).hexdigest()
        with patch(
            'apps.payments.gateway.RazorpayGateway.fetch_payment',
            return_value={**payment, 'status': 'authorized'},
        ):
            self.assertEqual(
                self.client.post(
                    reverse('payments:verify_payment'), body, content_type='application/json'
                ).status_code,
                202,
            )
        self.assertEqual(MembershipPeriod.objects.count(), 0)
        with patch('apps.payments.gateway.RazorpayGateway.fetch_payment', return_value=payment):
            self.assertTrue(
                self.client.post(
                    reverse('payments:verify_payment'), body, content_type='application/json'
                ).json()['success']
            )

    def test_payment_must_match_order_amount_currency_and_capture(self):
        txn = self.txn(gateway_transaction_id='order_capture')
        for bad in [
            {'order_id': 'other'},
            {'amount': 1},
            {'currency': 'USD'},
            {'status': 'authorized'},
            {'amount_refunded': 999999},
        ]:
            with self.assertRaises(ValidationError):
                process_successful_payment(txn.gateway_transaction_id, self.payment(txn, **bad))
        txn.refresh_from_db()
        self.assertIsNone(txn.captured_at)

    def test_capture_webhook_idempotency(self):
        txn = self.txn(gateway_transaction_id='order_webhook', tier=self.tier)
        for _ in range(2):
            self.assertEqual(
                self.webhook(
                    'payment.captured', {'payment': {'entity': self.payment(txn)}}
                ).status_code,
                200,
            )
        self.assertEqual(MembershipPeriod.objects.count(), 1)
        self.assertEqual(GatewayEvent.objects.count(), 1)

    def test_unsigned_webhooks_cannot_verify_accounts_or_payments(self):
        self.creator.kyc_status = 'pending'
        self.creator.save()
        for name in ['payments:razorpay_webhook', 'accounts:razorpay_webhook']:
            self.assertEqual(
                self.webhook(
                    'account.activated',
                    {'account': {'entity': {'id': 'fake'}}},
                    False,
                    url=reverse(name),
                ).status_code,
                400,
            )
        self.creator.refresh_from_db()
        self.assertEqual(self.creator.kyc_status, 'pending')

    def test_malformed_webhook_does_not_save_event(self):
        self.assertEqual(
            self.webhook('payment.captured', {'payment': {'entity': []}}).status_code, 400
        )
        self.assertEqual(GatewayEvent.objects.count(), 0)

    def test_historical_payment_retains_original_membership_dates(self):
        txn = self.txn(gateway_transaction_id='order_old', tier=self.tier)
        past = timezone.now() - timedelta(days=60)
        process_successful_payment(
            txn.gateway_transaction_id, self.payment(txn, created_at=int(past.timestamp()))
        )
        self.assertFalse(active_memberships(self.email).exists())
        self.assertLess(txn.membership_period.expires_at, timezone.now())

    def test_renewal_stacks_periods_without_permanent_access(self):
        txn = self.txn(gateway_transaction_id='order_first', tier=self.tier)
        process_successful_payment(txn.gateway_transaction_id, self.payment(txn))
        second = self.txn(gateway_transaction_id='order_second', tier=self.tier)
        process_successful_payment(second.gateway_transaction_id, self.payment(second))
        self.assertEqual(second.membership_period.starts_at, txn.membership_period.expires_at)
        self.assertEqual(active_memberships(self.email).count(), 1)

    def test_refunds_revoke_access_and_reduce_earnings(self):
        txn = self.txn(gateway_transaction_id='order_refund', tier=self.tier)
        process_successful_payment(txn.gateway_transaction_id, self.payment(txn))
        record_refund(txn, 4950)
        self.assertFalse(active_memberships(self.email).exists())
        self.assertEqual(get_payout_balance(self.creator)['available_balance_paise'], 4207)
        record_refund(txn, 9900)
        self.assertEqual(get_payout_balance(self.creator)['available_balance_paise'], 0)

    def test_refund_before_capture_is_reconciled(self):
        txn = self.txn(gateway_transaction_id='order_early_refund', tier=self.tier)
        payment = self.payment(txn, status='refunded', amount_refunded=9900)
        with patch('apps.payments.gateway.RazorpayGateway.fetch_payment', return_value=payment):
            response = self.webhook(
                'refund.processed', {'refund': {'entity': {'payment_id': payment['id']}}}
            )
        self.assertEqual(response.status_code, 200)
        txn.refresh_from_db()
        self.assertEqual(txn.status, 'refunded')
        self.assertFalse(active_memberships(self.email).exists())

    def test_repeat_capture_cannot_restore_refunded_access(self):
        txn = self.txn(gateway_transaction_id='order_repeat', tier=self.tier)
        process_successful_payment(txn.gateway_transaction_id, self.payment(txn))
        record_refund(txn, 100)
        process_successful_payment(txn.gateway_transaction_id, self.payment(txn))
        txn.refresh_from_db()
        self.assertEqual(txn.status, 'refunded')

    def test_dispute_holds_earnings_and_won_restores_existing_access(self):
        txn = self.txn(gateway_transaction_id='order_dispute', tier=self.tier)
        process_successful_payment(txn.gateway_transaction_id, self.payment(txn))
        entity = {'payment_id': self.payment(txn)['id'], 'status': 'open'}
        self.assertEqual(
            self.webhook('payment.dispute.created', {'dispute': {'entity': entity}}).status_code,
            200,
        )
        self.assertFalse(active_memberships(self.email).exists())
        self.assertEqual(get_payout_balance(self.creator)['available_balance_paise'], 0)
        entity['status'] = 'won'
        self.webhook('payment.dispute.closed', {'dispute': {'entity': entity}}, event_id='won')
        self.assertTrue(active_memberships(self.email).exists())

    @override_settings(RAZORPAY_ROUTE_ENABLED=True)
    def test_legacy_transferred_funds_not_withdrawable(self):
        txn = self.txn(gateway_transaction_id='order_transfer')
        with patch(
            'apps.payments.gateway.RazorpayGateway.payment_transfers',
            return_value=[{'amount': 8415, 'status': 'processed', 'amount_reversed': 0}],
        ):
            process_successful_payment(txn.gateway_transaction_id, self.payment(txn))
        self.assertEqual(get_payout_balance(self.creator)['available_balance_paise'], 0)

    def test_invalid_json_reports_400(self):
        self.signin()
        self.assertEqual(
            self.client.post(
                reverse('payments:initiate_checkout'), '[1]', content_type='application/json'
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                reverse('payments:initiate_checkout'), 'broken', content_type='application/json'
            ).status_code,
            400,
        )

    def test_late_old_capture_does_not_extend_new_membership(self):
        current = self.txn(gateway_transaction_id='order_current', tier=self.tier)
        process_successful_payment(current.gateway_transaction_id, self.payment(current))
        expires = current.membership_period.expires_at
        old = self.txn(gateway_transaction_id='order_delayed', tier=self.tier)
        process_successful_payment(
            old.gateway_transaction_id,
            self.payment(old, created_at=int((timezone.now() - timedelta(days=60)).timestamp())),
        )
        current.membership_period.refresh_from_db()
        self.assertEqual(current.membership_period.expires_at, expires)
        self.assertEqual(active_memberships(self.email).count(), 1)

    def test_refunding_current_period_makes_paid_renewal_available(self):
        first = self.txn(gateway_transaction_id='order_renewal1', tier=self.tier)
        process_successful_payment(first.gateway_transaction_id, self.payment(first))
        second = self.txn(gateway_transaction_id='order_renewal2', tier=self.tier)
        process_successful_payment(second.gateway_transaction_id, self.payment(second))
        record_refund(first, 9900)
        self.assertEqual(active_memberships(self.email).get().transaction_id, second.pk)

    def test_gateway_uses_bounded_requests_and_payout_idempotency(self):
        from unittest.mock import Mock

        from apps.payments.gateway import RazorpayGateway

        response = Mock(status_code=200)
        response.json.return_value = {'id': 'pout_contract'}
        payout = Mock(
            reference_id='immutable-reference', fund_account_id='fa_fixture', amount_in_paise=50000
        )
        with patch('requests.request', return_value=response) as request:
            RazorpayGateway(payouts=True).create_payout(payout)
        self.assertEqual(
            request.call_args.kwargs['headers']['X-Payout-Idempotency'], 'immutable-reference'
        )
        self.assertEqual(request.call_args.kwargs['timeout'], (5, 20))

    def test_failed_payment_webhook_does_not_grant_access(self):
        txn = self.txn(gateway_transaction_id='order_failed', tier=self.tier)
        self.assertEqual(
            self.webhook(
                'payment.failed', {'payment': {'entity': self.payment(txn, status='failed')}}
            ).status_code,
            200,
        )
        txn.refresh_from_db()
        self.assertEqual(txn.status, 'failed')
        self.assertIsNone(txn.captured_at)
        self.assertEqual(MembershipPeriod.objects.count(), 0)

    def test_reconciliation_command_confirms_history_without_moving_money(self):
        from io import StringIO

        from django.core.management import call_command

        txn = self.txn(gateway_transaction_id='order_command', tier=self.tier)
        with (
            patch(
                'apps.payments.gateway.RazorpayGateway.order_payments',
                return_value=[self.payment(txn)],
            ),
            patch('apps.payments.gateway.RazorpayGateway.create_order') as create,
        ):
            output = StringIO()
            call_command('reconcile_payments', transaction_id=txn.pk, stdout=output)
        create.assert_not_called()
        txn.refresh_from_db()
        self.assertTrue(txn.funds_reconciled)
        self.assertIn('reconciled', output.getvalue())
