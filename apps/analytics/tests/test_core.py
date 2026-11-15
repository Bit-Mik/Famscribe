from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import close_old_connections, connections
from django.test import TransactionTestCase

from apps.accounts.models import Creator
from apps.analytics.models import Payout
from apps.analytics.services import (
    apply_payout_status,
    confirmed_transactions,
    execute_payout,
    get_audience_stats,
    get_daily_chart_data,
    get_payout_balance,
    request_payout,
)
from apps.common.test_support import ProjectFixtures, ProjectTestCase
from apps.payments.gateway import GatewayUnavailable
from apps.payments.services import process_successful_payment, record_refund


class AnalyticsTests(ProjectTestCase):
    def test_unconfirmed_legacy_success_is_not_earnings(self):
        self.txn(status='successful')
        self.assertEqual(get_payout_balance(self.creator)['available_balance_paise'], 0)

    def test_payout_requires_verified_identity_bank_and_provider_configuration(self):
        self.txn(amount=100000, confirmed=True)
        self.bank(False)
        with self.assertRaises(ValidationError):
            request_payout(self.creator, 50000)
        bank = self.creator.bank_account
        bank.is_verified = True
        bank.fund_account_id = 'fa_fixture'
        bank.save()
        self.creator.kyc_status = 'pending'
        self.creator.save()
        with self.assertRaises(ValidationError):
            request_payout(self.creator, 50000)

    def test_reservation_is_idempotent_and_cannot_exceed_balance(self):
        self.txn(amount=100000, confirmed=True)
        self.bank()
        reference = uuid4()
        first = request_payout(self.creator, 50000, reference_id=reference)
        self.assertEqual(request_payout(self.creator, 50000, reference_id=reference).pk, first.pk)
        with self.assertRaises(ValidationError):
            request_payout(self.creator, 50000)
        self.assertEqual(get_payout_balance(self.creator)['available_balance_paise'], 35000)

    def test_payout_execution_and_status_confirmations(self):
        self.txn(amount=100000, confirmed=True)
        self.bank()
        payout = request_payout(self.creator, 50000)
        entity = {
            'id': 'pout_fixture',
            'reference_id': str(payout.reference_id),
            'amount': 50000,
            'currency': 'INR',
            'fund_account_id': payout.fund_account_id,
            'status': 'processed',
        }
        with patch(
            'apps.payments.gateway.RazorpayGateway.create_payout', return_value=entity
        ) as create:
            self.assertEqual(execute_payout(payout.pk).status, 'completed')
            execute_payout(payout.pk)
            self.assertEqual(create.call_count, 1)
        apply_payout_status({**entity, 'status': 'queued'})
        payout.refresh_from_db()
        self.assertEqual(payout.status, 'completed')
        with self.assertRaises(ValidationError):
            apply_payout_status({**entity, 'amount': 1})

    def test_unknown_provider_result_retains_reservation_for_idempotent_retry(self):
        self.txn(amount=100000, confirmed=True)
        self.bank()
        payout = request_payout(self.creator, 50000)
        with patch(
            'apps.payments.gateway.RazorpayGateway.create_payout', side_effect=GatewayUnavailable
        ):
            with self.assertRaises(GatewayUnavailable):
                execute_payout(payout.pk)
        payout.refresh_from_db()
        self.assertEqual(payout.status, 'processing')
        self.assertEqual(get_payout_balance(self.creator)['available_balance_paise'], 35000)

    def test_refund_after_reservation_blocks_new_payout_execution(self):
        txn = self.txn(amount=100000, confirmed=True)
        self.bank()
        payout = request_payout(self.creator, 50000)
        record_refund(txn, 90000)
        with patch('apps.payments.gateway.RazorpayGateway.create_payout') as create:
            with self.assertRaises(ValidationError):
                execute_payout(payout.pk)
            create.assert_not_called()

    def test_large_and_partial_refunds_keep_exact_paise_without_integer_overflow(self):
        amount = 1_900_000_000
        txn = self.txn(amount=amount, confirmed=True)
        for refunded in [1, 123_456_789, amount - 1, amount]:
            record_refund(txn, refunded)
            expected = (
                txn.creator_earnings - (txn.creator_earnings * refunded + amount - 1) // amount
            )
            self.assertEqual(
                confirmed_transactions(self.creator).get(pk=txn.pk).net_earnings, expected
            )
            self.assertEqual(get_payout_balance(self.creator)['available_balance_paise'], expected)

    def test_zero_revenue_has_zero_chart_height(self):
        self.assertEqual([row['height_pct'] for row in get_daily_chart_data(self.creator)], [0] * 7)

    def test_audience_counts_distinct_current_buyers(self):
        for n in range(2):
            txn = self.txn(gateway_transaction_id=f'order_audience{n}', tier=self.tier)
            process_successful_payment(txn.gateway_transaction_id, self.payment(txn))
        stats = get_audience_stats(self.creator)
        self.assertEqual(stats['active_members'], 1)
        self.assertEqual(list(stats['tiers'])[0].active_subscribers, 1)

    def test_payout_command_defaults_to_listing_without_disbursement(self):
        from io import StringIO

        from django.core.management import call_command

        self.txn(amount=100000, confirmed=True)
        self.bank()
        payout = request_payout(self.creator, 50000)
        with patch('apps.payments.gateway.RazorpayGateway.create_payout') as create:
            output = StringIO()
            call_command('process_payouts', stdout=output)
        create.assert_not_called()
        payout.refresh_from_db()
        self.assertEqual(payout.status, 'requested')
        self.assertIn('requested', output.getvalue())


class PayoutConcurrencyTests(ProjectFixtures, TransactionTestCase):
    def test_parallel_reservations_do_not_spend_same_balance(self):
        self.txn(amount=100000, confirmed=True)
        self.bank()
        barrier = Barrier(2)

        def reserve(_):
            close_old_connections()
            creator = Creator.objects.get(pk=self.creator.pk)
            barrier.wait(timeout=5)
            try:
                return request_payout(creator, 50000).pk
            except ValidationError:
                return None
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(reserve, range(2)))
        self.assertEqual(sum(result is not None for result in results), 1)
        self.assertEqual(Payout.objects.count(), 1)

    def test_parallel_captures_deliver_exactly_one_paid_message(self):
        from apps.chat.models import ChatMessage

        txn = self.txn(
            gateway_transaction_id='order_concurrent',
            transaction_type='messaging',
            message_body='One message',
        )
        payment = self.payment(txn)
        barrier = Barrier(2)

        def capture(_):
            close_old_connections()
            barrier.wait(timeout=5)
            try:
                return process_successful_payment(txn.gateway_transaction_id, payment).pk
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(list(pool.map(capture, range(2))), [txn.pk, txn.pk])
        self.assertEqual(ChatMessage.objects.count(), 1)

    def test_parallel_tier_creations_cannot_exceed_four(self):
        from apps.products.models import MembershipTier

        for n in range(2):
            MembershipTier.objects.create(
                creator=self.creator, title=f'Existing {n}', price_in_paise=4900
            )
        barrier = Barrier(2)

        def create(n):
            close_old_connections()
            barrier.wait(timeout=5)
            try:
                return MembershipTier.objects.create(
                    creator_id=self.creator.pk, title=f'Concurrent {n}', price_in_paise=4900
                ).pk
            except ValidationError:
                return None
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(create, range(2)))
        self.assertEqual(sum(row is not None for row in results), 1)
        self.assertEqual(
            MembershipTier.objects.filter(creator=self.creator, is_active=True).count(), 4
        )
