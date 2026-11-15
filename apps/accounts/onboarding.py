"""Dashboard setup guidance derived from existing persisted account states."""

from django.urls import reverse


def setup_checklist(creator):
    published = (
        creator.products.filter(is_active=True).exists()
        or creator.tiers.filter(is_active=True).exists()
    )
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
    bank_done = bool(bank and bank.is_payout_ready)
    bank_status = (
        'Verified'
        if bank_done
        else 'Changes needed'
        if bank and bank.review_status == 'rejected'
        else 'Awaiting our review'
        if bank and bank.review_status == 'pending'
        else 'Details need attention'
        if bank and bank.verification_error
        else 'Bank check pending'
        if bank
        else 'Bank details needed'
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
            'title': 'Publish your first listing',
            'done': published,
            'status': 'Listing published'
            if published
            else 'Start with a free download or membership',
            'url': reverse('products:product_list'),
            'action': 'Create a listing',
        },
        {
            'title': 'Complete identity review',
            'done': creator.is_kyc_verified,
            'status': identity_status,
            'url': reverse('accounts:kyc_onboarding'),
            'action': 'Review identity details',
        },
        {
            'title': 'Verify your payout bank',
            'done': bank_done,
            'status': bank_status,
            'url': reverse('analytics:payouts'),
            'action': 'Review bank details',
            'open_bank': True,
        },
    ]
    return {
        'steps': steps,
        'complete': sum(step['done'] for step in steps),
        'total': len(steps),
        'preview_url': reverse('accounts:creator_profile', args=[creator.slug]),
    }
