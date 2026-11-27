from io import StringIO
from unittest.mock import patch

from django.contrib.auth.models import Permission, User
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.test import Client
from django.urls import reverse

from apps.accounts.models import BankAccount, BankReview
from apps.accounts.services import (
    review_bank_account,
    save_bank_account,
    verify_bank_account_penny_drop,
)
from apps.analytics.models import Payout
from apps.analytics.services import execute_payout, get_payout_balance, request_payout
from apps.common.test_support import ProjectTestCase


class BankReviewTests(ProjectTestCase):
    details = {
        'account_holder_name': 'Fixture Creator',
        'account_number': '98765432101',
        'ifsc_code': 'HDFC0000001',
    }

    def setUp(self):
        super().setUp()
        self.reviewer = User.objects.create_superuser(
            'operator', 'operator@example.test', 'Test operator password'
        )

    def review(self, bank, decision='approved', reason=''):
        return review_bank_account(bank.pk, self.reviewer, decision, reason, bank.revision)

    def test_operator_approval_stays_in_admin_and_finishes_creator_setup(self):
        self.creator.bio = 'My creator introduction.'
        self.creator.save()
        bank = save_bank_account(self.creator, self.details)
        creator_client = Client()
        creator_client.force_login(self.user)
        self.assertContains(
            creator_client.get(reverse('analytics:dashboard_root')), 'Set up your creator page'
        )
        self.client.force_login(self.reviewer)
        self.assertFalse(hasattr(self.reviewer, 'creator_profile'))
        url = reverse('admin:accounts_bankaccount_change', args=[bank.pk])
        response = self.client.post(
            url,
            {
                'review_revision': bank.revision,
                'review_status': 'approved',
                'review_reason': '',
                '_save': 'Save',
            },
        )
        self.assertRedirects(response, reverse('admin:accounts_bankaccount_changelist'))
        bank.refresh_from_db()
        self.assertEqual(bank.review_status, 'approved')
        self.assertIsNotNone(bank.reviewed_at)
        self.assertEqual(bank.reviews.get().reviewer, self.reviewer)
        self.assertFalse(bank.is_payout_ready)
        self.assertNotContains(
            creator_client.get(reverse('analytics:dashboard_root')), 'Set up your creator page'
        )
        self.assertContains(creator_client.get(reverse('analytics:payouts')), 'Bank check pending')

    def test_bank_reviewer_without_general_edit_permission_stays_in_review_queue(self):
        bank = save_bank_account(self.creator, self.details)
        reviewer = User.objects.create_user('bank-review-only', is_staff=True)
        reviewer.user_permissions.add(Permission.objects.get(codename='review_bankaccount'))
        self.client.force_login(reviewer)
        url = reverse('admin:accounts_bankaccount_change', args=[bank.pk])
        for button, expected in (
            ('_save', reverse('admin:accounts_bankaccount_changelist')),
            ('_continue', url),
        ):
            response = self.client.post(
                url,
                {
                    'review_revision': bank.revision,
                    'review_status': 'approved',
                    'review_reason': '',
                    button: 'Save',
                },
            )
            self.assertRedirects(response, expected)

    def test_submission_is_pending_and_does_not_contact_provider(self):
        self.client.force_login(self.user)
        with patch('apps.accounts.services.verify_bank_account_penny_drop') as provider:
            response = self.client.post(
                reverse('accounts:add_bank_account'), self.details, follow=True
            )
            provider.assert_not_called()
        bank = BankAccount.objects.get(creator=self.creator)
        self.assertEqual(bank.review_status, 'pending')
        self.assertEqual(bank.account_holder_name, 'FIXTURE CREATOR')
        self.assertFalse(bank.is_payout_ready)
        self.assertContains(response, 'Awaiting our review')
        self.assertNotContains(response, self.details['account_number'])
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)
        self.assertEqual(
            csrf_client.post(reverse('accounts:add_bank_account'), self.details).status_code, 403
        )

    def test_rejection_requires_reason_and_creators_cannot_approve_themselves(self):
        bank = save_bank_account(self.creator, self.details)
        with self.assertRaises(PermissionDenied):
            review_bank_account(bank.pk, self.user, 'approved', expected_revision=bank.revision)
        self.user.is_staff = self.user.is_superuser = True
        with self.assertRaises(PermissionDenied):
            review_bank_account(bank.pk, self.user, 'approved', expected_revision=bank.revision)
        self.user.is_staff = self.user.is_superuser = False
        staff = User.objects.create_user('unprivileged', is_staff=True)
        with self.assertRaises(PermissionDenied):
            review_bank_account(bank.pk, staff, 'approved', expected_revision=bank.revision)
        with self.assertRaises(ValidationError):
            self.review(bank, 'rejected', '   ')
        bank = self.review(
            bank, 'rejected', 'The account holder name does not match. Please correct it.'
        )
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse('analytics:payouts')), bank.review_reason)
        self.assertEqual(BankReview.objects.get().reviewer, self.reviewer)
        self.assertFalse(bank.is_payout_ready)
        self.client.post(
            reverse('accounts:add_bank_account'),
            {**self.details, 'review_status': 'approved', 'is_verified': 'on'},
        )
        bank.refresh_from_db()
        self.assertEqual(bank.review_status, 'pending')
        self.assertFalse(bank.is_verified)

    def test_bank_metadata_survives_legacy_submission_and_changes_require_review(self):
        details = {
            **self.details,
            'bank_name': 'HDFC Bank',
            'branch_name': 'Salt Lake',
            'account_type': 'savings',
        }
        self.client.force_login(self.user)
        self.assertEqual(
            self.client.post(reverse('accounts:add_bank_account'), details).status_code, 302
        )
        bank = BankAccount.objects.get(creator=self.creator)
        for field in ('bank_name', 'branch_name'):
            self.assertEqual(getattr(bank, field), details[field].upper())
        self.assertEqual(bank.account_type, details['account_type'])
        bank = self.review(bank)
        unchanged = save_bank_account(self.creator, self.details)
        self.assertEqual(unchanged.revision, bank.revision)
        self.assertEqual(unchanged.bank_name, 'HDFC BANK')
        self.assertEqual(unchanged.review_status, 'approved')

        self.client.force_login(self.reviewer)
        response = self.client.get(reverse('admin:accounts_bankaccount_change', args=[bank.pk]))
        self.assertContains(response, 'HDFC BANK')
        self.assertContains(response, 'SALT LAKE')
        self.assertNotContains(response, 'name="bank_name"')
        updated = save_bank_account(self.creator, {**details, 'branch_name': 'New Town'})
        self.assertEqual(updated.revision, bank.revision + 1)
        self.assertEqual(updated.review_status, 'pending')
        self.assertIsNone(updated.reviewed_at)
        self.assertFalse(updated.is_verified)
        self.assertEqual(updated.fund_account_id, '')
        self.assertEqual(updated.branch_name, 'NEW TOWN')

    def test_both_manual_approval_and_provider_verification_are_required_for_payouts(self):
        self.txn(amount=100000, confirmed=True)
        bank = self.bank(verified=True, reviewed=False)
        self.assertFalse(get_payout_balance(self.creator)['can_request_payout'])
        with self.assertRaises(ValidationError):
            request_payout(self.creator, 50000)
        self.review(bank)
        self.creator.refresh_from_db()
        self.assertTrue(get_payout_balance(self.creator)['can_request_payout'])
        payout = request_payout(self.creator, 50000)
        self.review(bank, 'rejected', 'Please submit a matching name.')
        with (
            patch('apps.payments.gateway.RazorpayGateway.create_payout') as provider,
            self.assertRaises(ValidationError),
        ):
            execute_payout(payout.pk)
        provider.assert_not_called()
        payout.refresh_from_db()
        self.assertEqual(payout.status, 'requested')

    def test_changed_details_clear_approval_provider_ids_and_reject_stale_review(self):
        bank = self.bank()
        old_revision = bank.revision
        updated = save_bank_account(self.creator, {**self.details, 'account_number': '11122233344'})
        self.assertEqual(updated.review_status, 'pending')
        self.assertIsNone(updated.reviewed_at)
        self.assertIsNone(updated.reviewed_by)
        self.assertEqual(updated.fund_account_id, '')
        self.assertFalse(updated.is_verified)
        with self.assertRaises(ValidationError):
            review_bank_account(
                updated.pk, self.reviewer, 'approved', expected_revision=old_revision
            )
        self.assertEqual(updated.reviews.count(), 1)
        self.client.force_login(self.reviewer)
        response = self.client.post(
            reverse('admin:accounts_bankaccount_change', args=[updated.pk]),
            {'review_revision': old_revision, 'review_status': 'approved', 'review_reason': ''},
        )
        self.assertContains(response, 'The creator changed these bank details.')
        updated.refresh_from_db()
        self.assertEqual(updated.review_status, 'pending')

    def test_unchanged_submission_keeps_review_and_processing_payout_blocks_edits(self):
        bank = save_bank_account(self.creator, self.details)
        bank = self.review(bank)
        unchanged = save_bank_account(self.creator, self.details)
        self.assertEqual(unchanged.revision, bank.revision)
        self.assertEqual(unchanged.review_status, 'approved')
        Payout.objects.create(creator=self.creator, status='processing', amount_in_paise=50000)
        with self.assertRaises(ValidationError):
            save_bank_account(self.creator, {**self.details, 'account_number': '11122233344'})
        with self.assertRaises(ValidationError):
            self.review(bank, 'rejected', 'Review this again')

    def test_admin_review_is_audited_and_does_not_start_provider_or_payout_operations(self):
        bank = save_bank_account(self.creator, self.details)
        self.client.force_login(self.reviewer)
        url = reverse('admin:accounts_bankaccount_change', args=[bank.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        with patch('requests.request') as provider:
            response = self.client.post(
                url,
                {
                    'review_revision': bank.revision,
                    'review_status': 'approved',
                    'review_reason': 'Your bank details passed our review.',
                    'is_verified': 'on',
                    '_save': 'Save',
                },
            )
            provider.assert_not_called()
        self.assertEqual(response.status_code, 302)
        bank.refresh_from_db()
        self.assertEqual(bank.review_status, 'approved')
        self.assertFalse(bank.is_verified)
        self.assertEqual(bank.reviews.count(), 1)
        self.client.force_login(self.user)
        self.assertContains(
            self.client.get(reverse('analytics:payouts')), 'Your bank details passed our review.'
        )

    def test_reviewer_with_specific_permission_can_review_and_inactive_reviewer_cannot(self):
        bank = save_bank_account(self.creator, self.details)
        staff = User.objects.create_user('bankstaff', is_staff=True)
        staff.user_permissions.add(Permission.objects.get(codename='review_bankaccount'))
        self.client.force_login(staff)
        response = self.client.post(
            reverse('admin:accounts_bankaccount_change', args=[bank.pk]),
            {
                'review_revision': bank.revision,
                'review_status': 'rejected',
                'review_reason': 'Check the name.',
                '_save': 'Save',
            },
        )
        self.assertEqual(response.status_code, 302)
        staff.is_active = False
        staff.save()
        with self.assertRaises(PermissionDenied):
            review_bank_account(bank.pk, staff, 'approved', expected_revision=bank.revision)

    def test_provider_command_is_read_only_by_default_and_blocks_unapproved_details(self):
        bank = save_bank_account(self.creator, self.details)
        with patch(
            'apps.accounts.management.commands.verify_bank_accounts.verify_bank_account_penny_drop'
        ) as verify:
            call_command('verify_bank_accounts', bank_id=bank.pk, stdout=StringIO())
            verify.assert_not_called()
        with patch('requests.request') as provider, self.assertRaises(ValidationError):
            verify_bank_account_penny_drop(bank)
        provider.assert_not_called()

    def test_invalid_submission_preserves_fields_and_reopens_dialog(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse('accounts:add_bank_account'), {**self.details, 'account_number': 'invalid'}
        )
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, 'Enter a valid bank account number.', status_code=400)
        self.assertContains(response, 'data-open-on-load', status_code=400)
        self.assertContains(response, 'Fixture Creator', status_code=400)
        self.assertFalse(BankAccount.objects.exists())
