from apps.accounts.onboarding import setup_checklist
from apps.common.test_support import ProjectTestCase


class OnboardingTests(ProjectTestCase):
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
        self.assertEqual(setup['steps'][2]['status'], 'Start with a free download or membership')
        self.client.force_login(self.user)
        response = self.client.get('/creator/dashboard/')
        self.assertContains(response, 'Set up your creator page')
        self.assertContains(response, 'You can publish free listings now.')
        self.assertContains(response, '1 of 5 setup tasks complete')

    def test_identity_submission_rejection_and_approval_are_actual_states(self):
        self.creator.kyc_status = 'pending'
        self.creator.kyc_id_type = 'passport'
        self.creator.kyc_id_number = 'FIXTURE0001'
        self.creator.kyc_id_document = 'fixtures/test-id.pdf'
        self.assertEqual(
            setup_checklist(self.creator)['steps'][3]['status'], 'Submitted for review'
        )
        self.creator.kyc_status = 'rejected'
        self.assertEqual(
            setup_checklist(self.creator)['steps'][3]['status'], 'Submit new identity details'
        )
        self.creator.kyc_status = 'verified'
        self.assertTrue(setup_checklist(self.creator)['steps'][3]['done'])

    def test_bank_requires_both_verification_and_provider_identity(self):
        bank = self.bank(verified=True)
        bank.fund_account_id = ''
        bank.save()
        self.creator.refresh_from_db()
        self.assertFalse(setup_checklist(self.creator)['steps'][4]['done'])
        bank.fund_account_id = 'fa_fixture'
        bank.save()
        self.creator.refresh_from_db()
        self.assertTrue(setup_checklist(self.creator)['steps'][4]['done'])
        bank.is_verified = False
        bank.verification_error = 'Provider rejected account details'
        bank.save()
        self.creator.refresh_from_db()
        self.assertEqual(
            setup_checklist(self.creator)['steps'][4]['status'], 'Details need attention'
        )
