"""Consistent creator-facing bank status without changing payout eligibility."""


def get_bank_status(bank):
    if not bank:
        return {
            'ready': False,
            'needs_details': True,
            'label': 'Bank details needed',
            'heading': 'Add your payout bank',
            'description': 'Add the bank account you want to receive payouts in.',
        }
    if bank.is_payout_ready:
        return {
            'ready': True,
            'needs_details': False,
            'label': 'Verified',
            'heading': 'Bank verified',
            'description': 'Your bank review and bank check are complete.',
        }
    if bank.review_status == bank.ReviewStatus.REJECTED:
        return {
            'ready': False,
            'needs_details': True,
            'label': 'Changes needed',
            'heading': 'Bank details need changes',
            'description': 'Please read our message below and submit corrected details.',
        }
    if bank.review_status != bank.ReviewStatus.APPROVED or not bank.reviewed_at:
        return {
            'ready': False,
            'needs_details': False,
            'label': 'Awaiting our review',
            'heading': 'Awaiting our review',
            'description': 'We’ll review your bank details before allowing payouts. '
            'Check this page for an update.',
        }
    if bank.verification_error:
        return {
            'ready': False,
            'needs_details': False,
            'label': 'Details need attention',
            'heading': 'Bank check needs attention',
            'description': 'Your bank details are approved, but the bank check needs attention. '
            'Our team can review it; your saved details remain unchanged.',
        }
    return {
        'ready': False,
        'needs_details': False,
        'label': 'Bank check pending',
        'heading': 'Bank details approved',
        'description': 'Our review is complete. The separate bank check must finish before '
        'payouts can be requested. You don’t need to submit your details again.',
    }
