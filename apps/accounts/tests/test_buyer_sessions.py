from django.contrib.auth.tokens import default_token_generator
from django.test import Client
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from apps.common.test_support import ProjectTestCase
from apps.payments.services import grant_membership


class BuyerSessionValidationTests(ProjectTestCase):
    def setUp(self):
        super().setUp()
        self.email = self.user.email
        self.client.force_login(self.user)
        self.signin()

    def reset_password(self):
        recovery_client = Client()
        url = reverse(
            'accounts:password_reset_confirm',
            kwargs={
                'uidb64': urlsafe_base64_encode(force_bytes(self.user.pk)),
                'token': default_token_generator.make_token(self.user),
            },
        )
        response = recovery_client.get(url)
        self.assertEqual(response.status_code, 302)
        response = recovery_client.post(
            response.url,
            {
                'new_password1': 'Recovered account!2026',
                'new_password2': 'Recovered account!2026',
            },
        )
        self.assertRedirects(
            response, reverse('accounts:password_reset_complete'), fetch_redirect_response=False
        )
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('Recovered account!2026'))

    def test_password_reset_denies_the_old_sessions_first_private_purchase_request(self):
        purchase = self.txn(confirmed=True, product=self.product)
        self.reset_password()
        response = self.client.get(
            reverse('payments:purchase_status', args=[purchase.reference_id])
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse('accounts:buyer_signin') + '?'))
        self.assertNotIn('buyer_identity_id', self.client.session)

    def test_password_reset_denies_the_old_sessions_first_library_request(self):
        self.txn(confirmed=True, product=self.product)
        self.reset_password()
        response = self.client.get(reverse('accounts:buyer_settings'))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse('accounts:buyer_signin') + '?'))

    def test_password_reset_denies_the_old_sessions_first_membership_cancellation(self):
        purchase = self.txn(confirmed=True, tier=self.tier)
        grant_membership(purchase)
        self.reset_password()
        response = self.client.post(reverse('accounts:cancel_membership', args=[self.tier.pk]))
        self.assertEqual(response.status_code, 401)
        purchase.membership_period.refresh_from_db()
        self.assertIsNone(purchase.membership_period.revoked_at)

    def test_an_inactive_django_account_cannot_use_its_retained_buyer_identity(self):
        purchase = self.txn(confirmed=True, product=self.product)
        self.user.is_active = False
        self.user.save(update_fields=['is_active'])
        response = self.client.get(
            reverse('payments:purchase_status', args=[purchase.reference_id])
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse('accounts:buyer_signin') + '?'))

    def test_fresh_password_signin_after_recovery_restores_buyer_access(self):
        purchase = self.txn(confirmed=True, product=self.product)
        self.reset_password()
        response = self.client.post(
            reverse('accounts:creator_login'),
            {'username': self.user.email, 'password': 'Recovered account!2026'},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            self.client.get(
                reverse('payments:purchase_status', args=[purchase.reference_id])
            ).status_code,
            200,
        )

    def test_verified_email_proof_without_a_django_login_retains_consumer_access(self):
        email_client = self.signin(client=Client())
        purchase = self.txn(confirmed=True, product=self.product)
        self.assertNotIn('_auth_user_id', email_client.session)
        self.assertEqual(
            email_client.get(
                reverse('payments:purchase_status', args=[purchase.reference_id])
            ).status_code,
            200,
        )
