from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import BankAccount, Creator
from apps.common.test_support import ProjectTestCase
from apps.payments import wallet
from apps.payments.models import Transaction, WalletEntry, WalletSubscription
from apps.payments.renewals import activate_checkout
from apps.payments.services import process_successful_payment


@override_settings(
    WALLET_ENABLED=True,
    IS_DEMO=True,
    RAZORPAY_KEY_ID='rzp_test_fixture',
    RAZORPAY_KEY_SECRET='fixture-secret',
)
class CheckoutRenewalTests(ProjectTestCase):
    def checkout(self, **changes):
        self.signin()
        data = {
            'tier_id': self.tier.pk,
            'auto_renew': 'yes',
            'renewal_price': self.tier.price_in_paise,
            **changes,
        }
        with patch(
            'apps.payments.gateway.RazorpayGateway.create_order',
            return_value={
                'id': 'order_fixture',
                'amount': self.tier.price_in_paise,
                'currency': 'INR',
            },
        ):
            return self.client.post(reverse('payments:initiate_checkout'), data)

    def capture(self, txn):
        with self.captureOnCommitCallbacks(execute=True):
            process_successful_payment(txn.gateway_transaction_id, self.payment(txn))

    def test_paid_renewal_activates_only_after_capture_and_does_not_need_buyer_kyc_or_bank(self):
        buyer = User.objects.create_user('ordinary-buyer', self.email)
        Creator.objects.create(user=buyer, slug='ordinary-buyer', kyc_status='pending')
        self.client.force_login(buyer)
        response = self.checkout()
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(BankAccount.objects.filter(creator__user=buyer).exists())
        self.assertFalse(WalletSubscription.objects.exists())
        txn = Transaction.objects.get()
        self.assertIsNotNone(txn.wallet_renewal_consent_at)
        self.capture(txn)
        sub = WalletSubscription.objects.get()
        self.assertTrue(sub.enabled)
        self.assertEqual(sub.authorised_price_paise, 9900)
        self.assertEqual(sub.wallet.balance_paise, 0)
        txn.refresh_from_db()
        self.assertIsNotNone(txn.wallet_renewal_processed_at)

    def test_unchecking_renewal_keeps_one_time_purchase(self):
        self.assertEqual(self.checkout(auto_renew='no').status_code, 200)
        self.capture(Transaction.objects.get())
        self.assertFalse(WalletSubscription.objects.exists())

    def test_stale_renewal_price_is_rejected_before_order_creation(self):
        response = self.checkout(renewal_price=100)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Transaction.objects.exists())

    def test_free_membership_renews_once_without_money_or_creator_kyc(self):
        self.tier.price_in_paise = 0
        self.tier.save(update_fields=['price_in_paise'])
        self.creator.kyc_status = 'pending'
        self.creator.save(update_fields=['kyc_status'])
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.checkout().status_code, 200)
        sub = WalletSubscription.objects.get()
        self.assertTrue(sub.enabled)
        txn = Transaction.objects.get()
        txn.captured_at = timezone.now() - timedelta(days=31)
        txn.save(update_fields=['captured_at'])
        period = txn.membership_period
        period.starts_at = txn.captured_at
        period.expires_at = txn.captured_at + timedelta(days=30)
        period.save()
        sub.next_due_at = period.expires_at
        sub.save()
        self.assertTrue(wallet.renew_subscription(sub.pk))
        self.assertFalse(wallet.renew_subscription(sub.pk))
        self.assertEqual(Transaction.objects.count(), 2)
        self.assertFalse(WalletEntry.objects.exists())
        self.assertEqual(wallet.wallet_for(self.email).balance_paise, 0)

    def test_old_capture_replay_cannot_reenable_cancelled_renewal(self):
        self.checkout()
        txn = Transaction.objects.get()
        self.capture(txn)
        wallet.set_subscription(self.email, self.tier, False)
        # Simulate delayed activation retry while retaining the user's newer cancellation.
        Transaction.objects.filter(pk=txn.pk).update(wallet_renewal_processed_at=None)
        activate_checkout(txn.pk)
        self.capture(txn)
        self.assertFalse(WalletSubscription.objects.get().enabled)
        self.assertEqual(Transaction.objects.count(), 1)

    def test_wallet_cancellation_while_checkout_is_pending_survives_later_capture(self):
        self.assertEqual(self.checkout().status_code, 200)
        txn = Transaction.objects.get()
        response = self.client.post(
            reverse('wallet:subscription', args=[self.tier.pk]), {'enabled': 'no'}
        )
        self.assertRedirects(response, reverse('wallet:home'), fetch_redirect_response=False)
        self.capture(txn)
        sub = WalletSubscription.objects.get()
        self.assertFalse(sub.enabled)
        self.assertGreater(sub.consent_at, txn.wallet_renewal_consent_at)
        self.assertIsNone(txn.membership_period.revoked_at)
        txn.refresh_from_db()
        self.assertIsNotNone(txn.wallet_renewal_processed_at)

    def test_ending_access_while_checkout_is_pending_keeps_renewal_off_after_capture(self):
        self.assertEqual(self.checkout().status_code, 200)
        txn = Transaction.objects.get()
        response = self.client.post(reverse('accounts:cancel_membership', args=[self.tier.pk]))
        self.assertRedirects(
            response, reverse('accounts:buyer_settings'), fetch_redirect_response=False
        )
        self.capture(txn)
        sub = WalletSubscription.objects.get()
        self.assertFalse(sub.enabled)
        self.assertGreater(sub.consent_at, txn.wallet_renewal_consent_at)

    def test_cancellation_before_the_pending_transaction_exists_records_the_newer_choice(self):
        self.signin()
        old_consent = timezone.now()
        wallet.set_subscription(self.email, self.tier, False)
        sub = WalletSubscription.objects.filter(wallet__buyer__email=self.email).first()
        self.assertIsNotNone(sub)
        self.assertFalse(sub.enabled)
        txn = self.txn(
            tier=self.tier,
            gateway_transaction_id='order_delayed_fixture',
            wallet_renewal_consent_at=old_consent,
        )
        self.capture(txn)
        sub.refresh_from_db()
        self.assertFalse(sub.enabled)

    def test_new_checkout_consent_after_cancellation_can_enable_renewal(self):
        self.signin()
        wallet.set_subscription(self.email, self.tier, False)
        self.assertEqual(self.checkout().status_code, 200)
        txn = Transaction.objects.get()
        self.capture(txn)
        sub = WalletSubscription.objects.get()
        self.assertTrue(sub.enabled)
        self.assertEqual(sub.consent_at, txn.wallet_renewal_consent_at)

    def test_access_cancellation_with_wallet_disabled_survives_later_activation(self):
        self.assertEqual(self.checkout().status_code, 200)
        txn = Transaction.objects.get()
        with override_settings(WALLET_ENABLED=False):
            response = self.client.post(reverse('accounts:cancel_membership', args=[self.tier.pk]))
        self.assertRedirects(
            response, reverse('accounts:buyer_settings'), fetch_redirect_response=False
        )
        self.capture(txn)
        self.assertFalse(WalletSubscription.objects.get().enabled)

    def test_other_buyers_cancellation_does_not_withdraw_the_pending_buyers_consent(self):
        self.assertEqual(self.checkout().status_code, 200)
        txn = Transaction.objects.get()
        self.signin('other-buyer@example.test')
        self.client.post(reverse('accounts:cancel_membership', args=[self.tier.pk]))
        self.capture(txn)
        self.assertTrue(
            WalletSubscription.objects.get(wallet__buyer__email=self.email, tier=self.tier).enabled
        )

    def test_cancelling_an_existing_subscription_preserves_its_price_and_due_date(self):
        self.assertEqual(self.checkout().status_code, 200)
        self.capture(Transaction.objects.get())
        sub = WalletSubscription.objects.get()
        original_price, original_due = sub.authorised_price_paise, sub.next_due_at
        wallet.set_subscription(self.email, self.tier, False)
        sub.refresh_from_db()
        self.assertFalse(sub.enabled)
        self.assertEqual(sub.authorised_price_paise, original_price)
        self.assertEqual(sub.next_due_at, original_due)

    def test_wallet_validation_failure_is_reported_without_partially_ending_access(self):
        self.assertEqual(self.checkout().status_code, 200)
        txn = Transaction.objects.get()
        self.capture(txn)
        current_wallet = wallet.wallet_for(self.email)
        current_wallet.is_demo = False
        current_wallet.save(update_fields=['is_demo'])
        response = self.client.post(reverse('accounts:cancel_membership', args=[self.tier.pk]))
        self.assertEqual(response.status_code, 400)
        self.assertIn('error', response.json())
        txn.membership_period.refresh_from_db()
        self.assertIsNone(txn.membership_period.revoked_at)
        self.assertTrue(WalletSubscription.objects.get().enabled)

    def test_worker_recovers_missed_activation_and_read_only_run_has_no_effect(self):
        self.checkout()
        txn = Transaction.objects.get()
        process_successful_payment(txn.gateway_transaction_id, self.payment(txn))
        self.assertFalse(WalletSubscription.objects.exists())
        call_command('process_wallet_renewals', stdout=StringIO())
        self.assertFalse(WalletSubscription.objects.exists())
        call_command('process_wallet_renewals', execute=True, stdout=StringIO())
        self.assertTrue(WalletSubscription.objects.get().enabled)
        self.assertEqual(Transaction.objects.count(), 1)
