from datetime import timedelta
from unittest.mock import patch

from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.common.test_support import ProjectTestCase
from apps.payments.gateway import GatewayUnavailable
from apps.payments.models import MembershipPeriod, Transaction
from apps.payments.services import grant_membership


class PurchaseTests(ProjectTestCase):
    def url(self, txn, recheck=False):
        return reverse(
            'payments:recheck_purchase' if recheck else 'payments:purchase_status',
            args=[txn.reference_id],
        )

    def test_anonymous_signin_redirect_keeps_purchase_destination(self):
        txn = self.txn(product=self.product, item_title='Private order')
        response = self.client.get(self.url(txn))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/creator/auth/sign-in/?next=', response.url)
        self.assertNotContains(response, 'Private order', status_code=302)

    def test_other_buyer_and_creator_login_cannot_read_or_recheck(self):
        txn = self.txn(product=self.product, item_title='Private order')
        self.signin('other@example.com')
        with patch('apps.payments.purchases.process_successful_payment') as provider:
            self.assertEqual(self.client.get(self.url(txn)).status_code, 404)
            self.assertEqual(self.client.post(self.url(txn, True)).status_code, 404)
            provider.assert_not_called()
        creator_client = Client()
        creator_client.force_login(self.user)
        self.assertEqual(creator_client.get(self.url(txn)).status_code, 302)

    def test_confirmed_product_has_private_download_link_even_if_archived(self):
        txn = self.txn(product=self.product, confirmed=True, item_title='Bought guide')
        self.product.is_active = False
        self.product.save()
        self.signin()
        with patch('apps.payments.purchases.process_successful_payment') as provider:
            response = self.client.get(self.url(txn))
            self.assertContains(response, 'Confirmed')
            self.assertContains(
                response, reverse('products:download_product', args=[self.product.pk])
            )
            self.assertIn('no-store', response['Cache-Control'])
            provider.assert_not_called()

    def test_legacy_success_without_capture_is_still_unconfirmed(self):
        txn = self.txn(status='successful', product=self.product)
        self.signin()
        response = self.client.get(self.url(txn))
        self.assertContains(response, 'Awaiting confirmation')
        self.assertNotContains(response, 'Download your purchase')

    def test_recheck_recovers_lost_callback_once_without_creating_an_order(self):
        txn = self.txn(tier=self.tier, gateway_transaction_id='order_lost', item_title='Gold')
        self.signin()
        with (
            patch(
                'apps.payments.gateway.RazorpayGateway.order_payments',
                return_value=[self.payment(txn)],
            ) as history,
            patch('apps.payments.gateway.RazorpayGateway.create_order') as create,
        ):
            for _ in range(2):
                response = self.client.post(self.url(txn, True), follow=True)
                self.assertContains(response, 'Confirmed')
            create.assert_not_called()
            self.assertEqual(history.call_count, 2)
        txn.refresh_from_db()
        self.assertIsNotNone(txn.captured_at)
        self.assertEqual(Transaction.objects.count(), 1)
        self.assertEqual(MembershipPeriod.objects.filter(transaction=txn).count(), 1)

    def test_authorized_wrong_amount_or_unavailable_provider_never_grants_access(self):
        txn = self.txn(product=self.product, gateway_transaction_id='order_pending')
        self.signin()
        for payment in [self.payment(txn, status='authorized'), self.payment(txn, amount=1)]:
            with patch(
                'apps.payments.gateway.RazorpayGateway.order_payments', return_value=[payment]
            ):
                response = self.client.post(self.url(txn, True), follow=True)
                self.assertContains(response, 'Capture is still unconfirmed')
                self.assertNotContains(response, 'Download your purchase')
        with patch(
            'apps.payments.gateway.RazorpayGateway.order_payments',
            side_effect=GatewayUnavailable('private provider diagnostic'),
        ):
            response = self.client.post(self.url(txn, True), follow=True)
            self.assertContains(response, 'temporarily unavailable')
            self.assertNotContains(response, 'private provider diagnostic')
        txn.refresh_from_db()
        self.assertIsNone(txn.captured_at)
        self.assertEqual(Transaction.objects.count(), 1)

    def test_refund_details_and_dispute_do_not_offer_download(self):
        txn = self.txn(
            product=self.product, confirmed=True, status='refunded', refunded_amount=1000
        )
        self.signin()
        response = self.client.get(self.url(txn))
        self.assertContains(response, 'Partially refunded')
        self.assertContains(response, '₹10.00')
        self.assertNotContains(response, 'Download your purchase')
        txn.status = 'disputed'
        txn.save()
        with patch('apps.payments.purchases.process_successful_payment') as provider:
            response = self.client.post(self.url(txn, True), follow=True)
            self.assertContains(response, 'Under review')
            provider.assert_not_called()

    def test_ended_and_upcoming_memberships_show_actual_access_state(self):
        txn = self.txn(tier=self.tier, confirmed=True)
        grant_membership(txn)
        self.signin()
        response = self.client.get(self.url(txn))
        self.assertContains(response, 'Active')
        self.assertContains(response, 'there are no automatic charges')
        period = txn.membership_period
        period.starts_at = timezone.now() + timedelta(days=30)
        period.expires_at = timezone.now() + timedelta(days=60)
        period.save()
        self.assertContains(self.client.get(self.url(txn)), 'Upcoming')
        period.revoked_at = timezone.now()
        period.save()
        self.assertContains(self.client.get(self.url(txn)), 'Ended')

    def test_recheck_requires_post_csrf_and_has_a_bounded_rate(self):
        txn = self.txn(product=self.product, gateway_transaction_id='order_limit')
        self.signin()
        self.assertEqual(self.client.get(self.url(txn, True)).status_code, 405)
        secured = Client(enforce_csrf_checks=True)
        self.signin(client=secured)
        self.assertEqual(secured.post(self.url(txn, True)).status_code, 403)
        with (
            patch('apps.payments.purchases.rate_limit', return_value=False),
            patch('apps.payments.purchases.process_successful_payment') as provider,
        ):
            self.assertContains(
                self.client.post(self.url(txn, True), follow=True), 'wait a few minutes'
            )
            provider.assert_not_called()
