from apps.accounts.onboarding import setup_checklist
from apps.common.test_support import ProjectTestCase


class OnboardingTests(ProjectTestCase):
    def test_completed_setup_disappears_and_bank_card_remains_verified(self):
        self.creator.bio = 'My creator introduction.'
        self.creator.save()
        self.bank(verified=True)
        self.client.force_login(self.user)
        overview = self.client.get('/creator/dashboard/')
        self.assertEqual(overview.context['setup']['complete'], 4)
        self.assertNotContains(overview, 'Set up your creator page')
        self.assertNotContains(overview, 'Review bank details')
        self.assertTrue(overview.context['bank_status']['ready'])
        self.assertContains(overview, 'Update bank details')
        payouts = self.client.get('/creator/dashboard/payouts/')
        self.assertEqual(payouts.context['bank_status'], overview.context['bank_status'])
        self.assertContains(payouts, 'Bank verified')

    def test_bank_approval_completes_setup_while_provider_verification_still_gates_payouts(self):
        self.creator.bio = 'My creator introduction.'
        self.creator.save()
        bank = self.bank(verified=False)
        self.client.force_login(self.user)
        for provider_flag in (False, True):
            # A verification flag alone cannot replace a real payout destination.
            bank.is_verified = provider_flag
            bank.save()
            overview = self.client.get('/creator/dashboard/')
            self.assertEqual(overview.context['setup']['complete'], 4)
            self.assertNotContains(overview, 'Set up your creator page')
            self.assertContains(overview, 'Bank check pending')
            self.assertNotContains(overview, 'Review bank details')
            self.assertFalse(overview.context['bank_status']['ready'])
            payouts = self.client.get('/creator/dashboard/payouts/')
            self.assertEqual(payouts.context['bank_status'], overview.context['bank_status'])
            self.assertNotContains(payouts, 'Your bank check is complete.')

    def test_bank_changes_restore_the_setup_task_and_require_review(self):
        from apps.accounts.services import save_bank_account

        self.creator.bio = 'My creator introduction.'
        self.creator.save()
        self.bank(verified=True)
        self.client.force_login(self.user)
        self.assertNotContains(self.client.get('/creator/dashboard/'), 'Set up your creator page')
        save_bank_account(
            self.creator,
            {
                'account_holder_name': 'Creator',
                'account_number': '98765432101',
                'ifsc_code': 'HDFC0000001',
            },
        )
        response = self.client.get('/creator/dashboard/')
        self.assertContains(response, 'Set up your creator page')
        self.assertContains(response, 'Awaiting our review')
        self.assertFalse(response.context['bank_status']['ready'])

    def test_setup_distinguishes_free_publishing_from_payment_and_payout_requirements(self):
        self.creator.kyc_status = 'pending'
        self.creator.bio = ''
        self.creator.save()
        self.tier.is_active = False
        self.tier.save()
        self.product.is_active = False
        self.product.save()
        setup = setup_checklist(self.creator)
        self.assertEqual(setup['complete'], 1)
        self.assertEqual(setup['total'], 4)
        self.client.force_login(self.user)
        response = self.client.get('/creator/dashboard/')
        self.assertContains(response, 'Set up your creator page')
        self.assertContains(response, 'You can publish free listings now.')
        self.assertContains(response, '1 of 4 setup tasks complete')
        self.assertNotContains(response, 'Publish your first listing')

    def test_identity_submission_rejection_and_approval_are_actual_states(self):
        self.creator.kyc_status = 'pending'
        self.creator.kyc_id_type = 'passport'
        self.creator.kyc_id_number = 'FIXTURE0001'
        self.creator.kyc_id_document = 'fixtures/test-id.pdf'
        self.assertEqual(
            setup_checklist(self.creator)['steps'][2]['status'], 'Submitted for review'
        )
        self.creator.kyc_status = 'rejected'
        self.assertEqual(
            setup_checklist(self.creator)['steps'][2]['status'], 'Submit new identity details'
        )
        self.creator.kyc_status = 'verified'
        self.assertTrue(setup_checklist(self.creator)['steps'][2]['done'])

    def test_bank_setup_uses_review_approval_and_preserves_provider_failures_on_payouts(self):
        bank = self.bank(verified=True)
        bank.fund_account_id = ''
        bank.save()
        self.creator.refresh_from_db()
        self.assertTrue(setup_checklist(self.creator)['steps'][3]['done'])
        self.assertFalse(bank.is_payout_ready)
        bank.fund_account_id = 'fa_fixture'
        bank.save()
        self.creator.refresh_from_db()
        self.assertTrue(setup_checklist(self.creator)['steps'][3]['done'])
        bank.is_verified = False
        bank.verification_error = 'Provider rejected account details'
        bank.save()
        self.creator.refresh_from_db()
        self.assertTrue(setup_checklist(self.creator)['steps'][3]['done'])
        self.assertEqual(
            setup_checklist(self.creator)['steps'][3]['status'], 'Bank details approved'
        )
        self.client.force_login(self.user)
        self.assertContains(
            self.client.get('/creator/dashboard/payouts/'), 'Bank check needs attention'
        )

    def test_unreviewed_approval_flag_does_not_complete_setup(self):
        bank = self.bank(verified=True)
        bank.reviewed_at = None
        bank.save()
        self.creator.refresh_from_db()
        self.assertFalse(setup_checklist(self.creator)['steps'][3]['done'])
