"""Buyer purchase details and safe recovery from a lost browser callback."""

from urllib.parse import urlencode

from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from apps.common.security import buyer_email, rate_limit
from apps.payments.gateway import GatewayUnavailable
from apps.payments.models import Transaction
from apps.payments.services import process_successful_payment


def buyer_purchase(request, reference_id):
    email = buyer_email(request)
    if not email:
        return None
    return get_object_or_404(
        Transaction.objects.select_related('creator__user', 'tier', 'product', 'membership_period'),
        reference_id=reference_id,
        buyer_email=email,
    )


def presentation(txn):
    if txn.status == Transaction.Status.DISPUTED:
        return {
            'label': 'Under review',
            'description': 'This payment is disputed. Access is suspended while the dispute is resolved.',
        }
    if txn.status == Transaction.Status.REFUNDED:
        label = 'Partially refunded' if txn.refunded_amount < txn.total_amount_paid else 'Refunded'
        return {
            'label': label,
            'description': 'This purchase no longer grants access. Contact support if you need help with the refund.',
        }
    if txn.status == Transaction.Status.SUCCESSFUL and txn.captured_at:
        return {'label': 'Confirmed', 'description': 'Your purchase is confirmed.'}
    if txn.status == Transaction.Status.FAILED:
        return {
            'label': 'Not confirmed',
            'description': 'Payment has not been confirmed. If your account was charged, check this purchase before trying another checkout.',
        }
    return {
        'label': 'Awaiting confirmation',
        'description': 'Payment capture has not been confirmed yet. Check this purchase before paying again.',
    }


def access_url(txn):
    if (
        txn.return_post_id
        and txn.return_post.creator_id == txn.creator_id
        and txn.return_post.tier_id == txn.tier_id
    ):
        return reverse('accounts:post_detail', args=[txn.creator.slug, txn.return_post_id])
    if txn.tier_id:
        return reverse('accounts:membership_detail', args=[txn.creator.slug, txn.tier_id])
    if txn.product_id:
        return reverse('products:download_product', args=[txn.product_id])
    return reverse('chat:buyer_chat', args=[txn.creator.slug])


def sign_in(request, reference_id):
    next_url = reverse('payments:purchase_status', args=[reference_id])
    return redirect(reverse('accounts:buyer_signin') + '?' + urlencode({'next': next_url}))


@never_cache
@require_GET
def status_view(request, reference_id):
    txn = buyer_purchase(request, reference_id)
    if txn is None:
        return sign_in(request, reference_id)
    state = presentation(txn)
    confirmed = txn.status == Transaction.Status.SUCCESSFUL and txn.captured_at is not None
    can_recheck = bool(
        txn.total_amount_paid
        and txn.gateway_transaction_id
        and txn.status != Transaction.Status.DISPUTED
    )
    return render(
        request,
        'payments/purchase_status.html',
        {
            'purchase': txn,
            'state': state,
            'access_url': access_url(txn),
            'confirmed': confirmed,
            'can_recheck': can_recheck,
            'recheck_result': request.GET.get('check', ''),
        },
    )


@never_cache
@require_POST
def recheck_view(request, reference_id):
    txn = buyer_purchase(request, reference_id)
    if txn is None:
        return sign_in(request, reference_id)
    if not rate_limit('purchase-recheck', txn.buyer_email, limit=10, seconds=300):
        result = 'wait'
    elif txn.status == Transaction.Status.DISPUTED:
        result = 'review'
    elif not txn.gateway_transaction_id or txn.total_amount_paid == 0:
        result = 'unavailable'
    else:
        try:
            process_successful_payment(txn.gateway_transaction_id)
            result = 'checked'
        except GatewayUnavailable:
            result = 'unavailable'
        except ValidationError:
            # A pending or mismatched provider response never grants access.
            result = 'pending'
    return redirect(
        reverse('payments:purchase_status', args=[reference_id])
        + '?'
        + urlencode({'check': result})
    )
