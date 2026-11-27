"""Dashboard setup guidance derived from existing persisted account states."""

from django.urls import reverse

from apps.accounts.bank_status import get_bank_status


def setup_checklist(creator):
    identity_sent = bool(creator.kyc_id_document and creator.kyc_id_type and creator.kyc_id_number)
    identity_status = (
        'Approved'
        if creator.is_kyc_verified
        else 'Submit new identity details'
        if creator.kyc_status == 'rejected'
        else 'Submitted for review'
        if identity_sent
        else 'Identity details needed'
    )
    bank = getattr(creator, 'bank_account', None)
    bank_status = get_bank_status(bank)
    # Completing the review finishes setup; provider checks still gate payouts.
    bank_review_complete = bool(
        bank and bank.review_status == bank.ReviewStatus.APPROVED and bank.reviewed_at
    )
    steps = [
        {
            'title': 'Activate your creator account',
            'done': creator.user.is_active and not creator.signup_pending,
            'status': 'Account active'
            if creator.user.is_active and not creator.signup_pending
            else 'Activation pending',
            'url': reverse('accounts:buyer_signin'),
            'action': 'Request activation link',
        },
        {
            'title': 'Introduce yourself',
            'done': bool(creator.bio.strip()),
            'status': 'Profile ready'
            if creator.bio.strip()
            else 'Add a short bio and display name',
            'url': reverse('accounts:settings_dashboard'),
            'action': 'Edit profile',
        },
        {
            'title': 'Complete identity review',
            'done': creator.is_kyc_verified,
            'status': identity_status,
            'url': reverse('accounts:kyc_onboarding'),
            'action': 'Review identity details',
        },
        {
            'title': 'Complete bank review',
            'done': bank_review_complete,
            'status': 'Bank details approved' if bank_review_complete else bank_status['label'],
            'url': reverse('analytics:payouts'),
            'action': 'Review bank details',
            'open_bank': True,
            'needs_details': bank_status['needs_details'],
            'note': bank_status['description'] if not bank_status['needs_details'] else '',
        },
    ]
    return {
        'steps': steps,
        'complete': sum(step['done'] for step in steps),
        'total': len(steps),
        'preview_url': reverse('accounts:creator_profile', args=[creator.slug]),
    }
