from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Creator, MagicLink
from apps.accounts.page_addresses import is_slug_available
from apps.accounts.services import (
    consume_magic_link,
    deactivate_creator,
    generate_magic_link_token,
    save_bank_account,
    send_signin_link,
    verify_bank_account_penny_drop,
)
from apps.common.test_support import ProjectTestCase
from apps.payments.gateway import GatewayUnavailable


class AccountsTests(ProjectTestCase):
    def test_identity_missing_fields_are_inline_and_cannot_change_verification(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse('accounts:kyc_mock_submit'), {'id_type': 'pan', 'id_number': ''}
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.context['form'].errors), {'kyc_id_number', 'kyc_id_document'})
        self.assertContains(response, 'aria-invalid="true"', count=2, status_code=400)
        # Three document controls plus the reusable, inert warning template.
        self.assertContains(response, 'data-field-warning', count=4, status_code=400)
        self.creator.refresh_from_db()
        self.assertEqual(self.creator.kyc_status, 'verified')
        self.assertFalse(self.creator.kyc_id_document)

    def test_identity_invalid_upload_preserves_other_fields_and_marks_only_the_file(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse('accounts:kyc_mock_submit'),
            {
                'id_type': 'passport',
                'id_number': 'SAMPLE0001',
                'id_document': SimpleUploadedFile('document.pdf', b'invalid file'),
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.context['form'].errors), {'kyc_id_document'})
        self.assertContains(response, 'value="SAMPLE0001"', status_code=400)
        self.assertContains(response, 'aria-invalid="true"', count=1, status_code=400)
        self.creator.refresh_from_db()
        self.assertFalse(self.creator.kyc_id_document)

    def test_email_only_session_is_not_authenticated(self):
        self.txn(confirmed=True, product=self.product)
        session = self.client.session
        session['buyer_email'] = self.email
        session.save()
        self.assertEqual(
            self.client.get(
                reverse('products:download_product', args=[self.product.pk])
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse('chat:buyer_send', args=[self.creator.slug]),
                {'buyer_email': self.email, 'body': 'hello'},
            ).status_code,
            401,
        )

    def test_magic_link_is_hashed_single_use_and_normalized(self):
        token = generate_magic_link_token(' FAN@Example.com ')
        self.assertFalse(MagicLink.objects.filter(token_digest=token).exists())
        self.assertEqual(consume_magic_link(token).email, self.email)
        self.assertIsNone(consume_magic_link(token))

    def test_expired_magic_link_rejected(self):
        token = generate_magic_link_token(self.email)
        MagicLink.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertIsNone(consume_magic_link(token))
        self.assertIsNone(consume_magic_link('bad'))

    def test_verification_rotates_session_and_rejects_external_redirect(self):
        session = self.client.session
        session['existing'] = 'test'
        session.save()
        old = session.session_key
        token = generate_magic_link_token(self.email)
        response = self.client.get(
            reverse('accounts:verify_magic_link'), {'token': token, 'next': 'https://evil.example/'}
        )
        self.assertEqual(response.url, reverse('accounts:buyer_settings'))
        self.assertNotEqual(self.client.session.session_key, old)
        self.assertIn('buyer_identity_id', self.client.session)
        second = Client()
        second.get(reverse('accounts:verify_magic_link'), {'token': token})
        self.assertNotIn('buyer_identity_id', second.session)

    def test_magic_request_does_not_disclose_token(self):
        response = self.client.post(
            reverse('accounts:request_magic_link'),
            {'email': self.email},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('debug_link', response.json())
        self.assertNotIn('url', response.json())
        self.assertEqual(len(mail.outbox), 1)

    def test_email_error_removes_token_and_reports_failure(self):
        with patch('apps.accounts.services.email.send_mail', side_effect=OSError('smtp')):
            response = self.client.post(
                reverse('accounts:request_magic_link'),
                {'email': self.email},
                content_type='application/json',
            )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(MagicLink.objects.count(), 0)

    def test_link_requests_are_throttled(self):
        for _ in range(5):
            self.assertEqual(
                self.client.post(
                    reverse('accounts:request_magic_link'), {'email': self.email}
                ).status_code,
                200,
            )
        self.assertEqual(
            self.client.post(
                reverse('accounts:request_magic_link'), {'email': self.email}
            ).status_code,
            429,
        )

    def test_logout_requires_post(self):
        for name in ['accounts:buyer_logout', 'accounts:creator_logout']:
            self.assertEqual(self.client.get(reverse(name)).status_code, 405)

    def test_legacy_pending_creator_activation_preserves_password(self):
        # Represent a pending account created before member-first signup.
        # The retired signup implementation is no longer needed to test activation.
        registered = User.objects.create_user(
            'newcreator', 'new@example.com', 'RandomFine!456', is_active=False
        )
        Creator.objects.create(user=registered, slug='new-artist', signup_pending=True)
        send_signin_link(registered.email, purpose='creator', user=registered)
        user = User.objects.get(username='newcreator')
        self.assertFalse(user.is_active)
        self.assertTrue(user.check_password('RandomFine!456'))
        import re

        url = re.search(r'https?://\S+', mail.outbox[-1].body).group()
        self.client.get(url)
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertFalse(user.creator_profile.signup_pending)

    def test_closed_account_cannot_be_activated_by_magic_link(self):
        self.creator.signup_pending = True
        self.creator.save()
        token = generate_magic_link_token(self.user.email, purpose='creator', user=self.user)
        deactivate_creator(self.creator)
        self.client.get(reverse('accounts:verify_magic_link'), {'token': token})
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)
        with patch('apps.accounts.services.send_signin_link') as send:
            self.client.post(reverse('accounts:request_magic_link'), {'email': self.user.email})
        self.assertEqual(send.call_args.kwargs['purpose'], 'buyer')

    def test_normal_user_gets_403_instead_of_dashboard_crash(self):
        user = User.objects.create_user('normal')
        self.client.force_login(user)
        for name in [
            'analytics:dashboard_root',
            'accounts:settings_dashboard',
            'products:tier_list',
            'content:post_list',
            'chat:inbox',
        ]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 403)

    def test_slug_feedback_queries_new_database_records(self):
        is_slug_available('new-name')
        creator = Creator.objects.create(user=User.objects.create_user('second'), slug='new-name')
        self.assertFalse(is_slug_available(creator.slug)['available'])
        self.assertFalse(is_slug_available('admin')['available'])

    def test_bank_change_rejects_stale_provider_response(self):
        bank = self.bank(False)

        def change(*args):
            save_bank_account(
                self.creator,
                {
                    'account_holder_name': 'Creator',
                    'account_number': '98765432101',
                    'ifsc_code': 'HDFC0000001',
                },
            )
            return {'id': 'cont_old'}

        with patch('apps.payments.gateway.RazorpayGateway.create_contact', side_effect=change):
            with self.assertRaises(GatewayUnavailable):
                verify_bank_account_penny_drop(bank)
        bank.refresh_from_db()
        self.assertEqual(bank.contact_id, '')
        self.assertFalse(bank.is_verified)

    def test_password_recovery_and_forms_render(self):
        for name in ['accounts:buyer_signin', 'accounts:password_reset']:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        self.assertEqual(
            self.client.post(
                reverse('accounts:password_reset'), {'email': self.user.email}
            ).status_code,
            302,
        )
        self.assertIn('/auth/reset/', mail.outbox[-1].body)

    def test_bank_adapter_creates_and_verifies_real_provider_entities(self):
        bank = self.bank(False)
        with (
            patch(
                'apps.payments.gateway.RazorpayGateway.create_contact',
                return_value={'id': 'cont_fixture'},
            ),
            patch(
                'apps.payments.gateway.RazorpayGateway.create_fund_account',
                return_value={'id': 'fa_new'},
            ),
            patch(
                'apps.payments.gateway.RazorpayGateway.validate_fund_account',
                return_value={
                    'id': 'fav_fixture',
                    'fund_account_id': 'fa_new',
                    'status': 'completed',
                    'results': {'account_status': 'active'},
                },
            ),
        ):
            verify_bank_account_penny_drop(bank)
        bank.refresh_from_db()
        self.assertTrue(bank.is_verified)
        self.assertEqual(bank.validation_id, 'fav_fixture')

    def test_account_closure_requires_password_and_preserves_purchase(self):
        self.txn(confirmed=True, product=self.product)
        self.client.force_login(self.user)
        self.client.post(reverse('accounts:deactivate_creator'), {'password': 'wrong'})
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)
        self.client.post(reverse('accounts:deactivate_creator'), {'password': 'StrongDemo!234'})
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)
        self.assertEqual(self.creator.transactions.count(), 1)
        self.signin()
        response = self.client.get(reverse('products:download_product', args=[self.product.pk]))
        self.assertEqual(response.status_code, 200)
        b''.join(response.streaming_content)

    def test_shared_demo_password_migration_disables_only_matching_seed_accounts(self):
        from importlib import import_module

        from django.apps import apps

        shared = User.objects.create_user('creator_alice', 'alice@example.com', 'password123')
        custom = User.objects.create_user('creator_bob', 'bob@example.com', 'CustomOwner!345')
        migration = import_module('apps.accounts.migrations.0010_disable_shared_demo_passwords')
        migration.disable_demo_passwords(apps, None)
        shared.refresh_from_db()
        custom.refresh_from_db()
        self.assertFalse(shared.has_usable_password())
        self.assertTrue(shared.is_active)
        self.assertTrue(custom.check_password('CustomOwner!345'))
