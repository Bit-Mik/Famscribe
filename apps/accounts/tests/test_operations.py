from unittest.mock import patch
from uuid import uuid4

from django.contrib import admin
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import RequestFactory, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.admin import CreatorAdmin, CreatorReviewForm
from apps.accounts.models import Creator, CreatorAction
from apps.analytics.models import Payout
from apps.common.test_support import ProjectTestCase
from apps.payments import wallet
from apps.payments.models import WalletEntry, WalletReview


class CreatorOperationsTests(ProjectTestCase):
    def setUp(self):
        super().setUp()
        self.operator = User.objects.create_superuser(
            'operations', 'ops@example.test', 'Test operations password'
        )
        self.panel = CreatorAdmin(Creator, admin.site)
        self.request = RequestFactory().post('/admin/')
        self.request.user = self.operator
        self.creator.kyc_id_type = 'passport'
        self.creator.kyc_id_number = 'sample-number'
        self.creator.kyc_id_document = 'sample/identity.pdf'
        self.creator.save()

    def form(self, **values):
        data = {
            'slug': self.creator.slug,
            'bio': self.creator.bio,
            'review_identity_revision': self.creator.identity_revision,
            'kyc_status': self.creator.kyc_status,
            'kyc_review_reason': '',
            'account_action': '',
            'action_reason': '',
        }
        return CreatorReviewForm(data={**data, **values}, instance=self.creator)

    def test_review_requires_reason_and_rejects_changed_documents(self):
        self.client.force_login(self.operator)
        self.assertEqual(
            self.client.get(
                reverse('admin:accounts_creator_change', args=[self.creator.pk])
            ).status_code,
            200,
        )
        self.assertFalse(self.form(kyc_status='rejected').is_valid())
        self.assertFalse(self.form(account_action='suspend').is_valid())
        Creator.objects.filter(pk=self.creator.pk).update(
            identity_revision=self.creator.identity_revision + 1
        )
        self.assertFalse(self.form().is_valid())
        self.assertEqual(CreatorAction.objects.count(), 0)

    def test_suspension_is_audited_blocks_checkout_and_can_be_restored(self):
        form = self.form(account_action='suspend', action_reason='Investigating a member report')
        self.assertTrue(form.is_valid(), form.errors)
        self.panel.save_model(self.request, form.save(commit=False), form, True)
        self.creator.refresh_from_db()
        self.assertFalse(self.creator.is_available)
        self.signin()
        with patch('apps.payments.gateway.RazorpayGateway.create_order') as provider:
            result = self.client.post(
                reverse('payments:initiate_checkout'), {'tier_id': self.tier.pk}
            )
            self.assertEqual(result.status_code, 400)
            provider.assert_not_called()
        self.client.force_login(self.user)
        self.assertEqual(
            self.client.post(reverse('content:post_list'), {'text': 'Cannot publish'}).status_code,
            403,
        )
        form = self.form(account_action='resume', action_reason='Review complete')
        self.assertTrue(form.is_valid(), form.errors)
        self.panel.save_model(self.request, form.save(commit=False), form, True)
        self.creator.refresh_from_db()
        self.assertTrue(self.creator.is_available)
        self.assertEqual(
            list(CreatorAction.objects.values_list('action', flat=True)), ['resume', 'suspend']
        )

    def test_processing_payout_and_concurrent_closure_block_account_restore(self):
        Payout.objects.create(creator=self.creator, amount_in_paise=50000, status='processing')
        form = self.form(account_action='suspend', action_reason='Review')
        self.assertTrue(form.is_valid(), form.errors)
        with self.assertRaises(ValidationError):
            self.panel.save_model(self.request, form.save(commit=False), form, True)
        Payout.objects.all().delete()
        form = self.form(account_action='resume', action_reason='Review complete')
        self.assertTrue(form.is_valid(), form.errors)
        Creator.objects.filter(pk=self.creator.pk).update(closed_at=timezone.now())
        with self.assertRaises(ValidationError):
            self.panel.save_model(self.request, form.save(commit=False), form, True)

    def test_operator_cannot_review_own_creator_and_readonly_financial_fields_stay_protected(self):
        from django.core.exceptions import PermissionDenied

        self.request.user = self.user
        form = self.form(kyc_status='rejected', kyc_review_reason='Own review')
        self.assertTrue(form.is_valid(), form.errors)
        with self.assertRaises(PermissionDenied):
            self.panel.save_model(self.request, form.save(commit=False), form, True)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse('admin:index')).status_code, 302)


@override_settings(WALLET_ENABLED=True, IS_DEMO=True)
class WalletOperationsTests(ProjectTestCase):
    def test_demo_operator_provisioning_is_private_and_does_not_promote_creator(self):
        import json
        import tempfile
        from io import StringIO
        from pathlib import Path

        from django.core.management import call_command
        from django.core.management.base import CommandError

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with override_settings(DEMO_ROOT=root):
                call_command('seed_demo_operations', stdout=StringIO())
                call_command('seed_demo_operations', stdout=StringIO())
            data = json.loads((root / 'operations-credentials.json').read_text())
            operator = User.objects.get(pk=data['user_id'])
            self.assertTrue(operator.is_staff)
            self.assertFalse(operator.is_superuser)
            self.assertTrue(operator.has_perm('accounts.review_bankaccount'))
            self.assertFalse(operator.has_perm('auth.change_user'))
            self.assertEqual((root / 'operations-credentials.json').stat().st_mode & 0o777, 0o600)
            self.user.refresh_from_db()
            self.assertFalse(self.user.is_staff)
        with override_settings(IS_DEMO=False), self.assertRaises(CommandError):
            call_command('seed_demo_operations', stdout=StringIO())

    def test_operator_freeze_is_audited_financial_fields_cannot_be_forged_and_refund_requires_confirmation(
        self,
    ):
        self.signin()
        wallet.start_topup(self.email, 50000, uuid4(), demo=True)
        current = wallet.wallet_for(self.email)
        txn = wallet.purchase(self.email, self.creator, uuid4(), product=self.product)[
            'transaction'
        ]
        operator = User.objects.create_superuser(
            'wallet-ops', 'wallet-ops@example.test', 'Test wallet password'
        )
        self.client.force_login(operator)
        url = reverse('admin:payments_wallet_change', args=[current.pk])
        response = self.client.post(
            url,
            {
                'frozen': 'on',
                'reason': 'Review funding complaint',
                'balance_paise': 9999999,
                '_save': 'Save',
            },
        )
        self.assertEqual(response.status_code, 302)
        current.refresh_from_db()
        self.assertTrue(current.frozen)
        self.assertEqual(current.balance_paise, 40100)
        self.assertEqual(WalletReview.objects.get().operator, operator)
        self.client.post(
            reverse('admin:payments_walletentry_change', args=[WalletEntry.objects.first().pk]),
            {'amount_paise': 9999999, '_save': 'Save'},
        )
        self.assertFalse(WalletEntry.objects.filter(amount_paise=9999999).exists())
        data = {'action': 'refund_wallet_purchase', '_selected_action': txn.pk}
        url = reverse('admin:payments_transaction_changelist')
        self.client.post(url, data)
        current.refresh_from_db()
        self.assertEqual(current.balance_paise, 40100)
        self.client.post(url, {**data, 'confirm': 'yes', 'reason': 'Member request'})
        self.client.post(url, {**data, 'confirm': 'yes', 'reason': 'Retry'})
        current.refresh_from_db()
        self.assertEqual(current.balance_paise, 50000)
        self.assertEqual(CreatorAction.objects.filter(action='wallet_refund').count(), 1)

    def test_delivery_failure_rolls_back_debit_and_retry_delivers_once(self):
        self.signin()
        wallet.start_topup(self.email, 50000, uuid4(), demo=True)
        key = uuid4()
        with patch(
            'apps.payments.wallet.deliver_paid_message',
            side_effect=RuntimeError('Simulated delivery failure'),
        ):
            with self.assertRaises(RuntimeError):
                wallet.purchase(self.email, self.creator, key, message_body='Question')
        self.assertEqual(wallet.wallet_for(self.email).balance_paise, 50000)
        self.assertEqual(WalletEntry.objects.count(), 1)
        wallet.purchase(self.email, self.creator, key, message_body='Question')
        self.assertEqual(wallet.wallet_for(self.email).balance_paise, 40100)
