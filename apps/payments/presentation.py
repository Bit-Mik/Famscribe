"""Public checkout response fields shared by direct and wallet payments."""

from django.conf import settings
from django.urls import reverse


def checkout_response(result):
    txn = result['transaction']
    from apps.payments.purchases import access_url

    return {
        'is_free': result['is_free'],
        'transaction_id': txn.pk,
        'order_id': txn.gateway_transaction_id,
        'paid_with_wallet': result.get('paid_with_wallet', False),
        'wallet_auto_renew': bool(txn.wallet_renewal_consent_at),
        'access_url': access_url(txn),
        'status_url': reverse('payments:purchase_status', args=[txn.reference_id]),
        'razorpay_key_id': settings.RAZORPAY_KEY_ID,
        'is_test_payment': txn.is_test_payment,
        'amount': txn.total_amount_paid,
        'currency': txn.currency,
        'name': txn.creator.user.get_full_name() or txn.creator.user.username,
        'description': txn.item_title,
    }
