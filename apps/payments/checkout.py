"""Checkout decisions shared by the public and versioned payment routes."""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.content.models import Post
from apps.payments import wallet
from apps.payments.gateway import RazorpayGateway, verify_signature
from apps.payments.models import Transaction, WalletTopUp
from apps.payments.services import create_checkout_transaction, process_successful_payment
from apps.products.models import DigitalProduct, MembershipTier


def integer_amount(value):
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise ValueError
    return int(value)


def start_checkout(email, data):
    if bool(data.get('tier_id')) == bool(data.get('product_id')):
        raise ValidationError('Select one product or membership.')
    tier = (
        MembershipTier.objects.get(pk=integer_amount(data['tier_id']))
        if data.get('tier_id')
        else None
    )
    product = (
        DigitalProduct.objects.get(pk=integer_amount(data['product_id']))
        if data.get('product_id')
        else None
    )
    renewal_consent_at = None
    if data.get('auto_renew') == 'yes':
        if not tier or not settings.WALLET_ENABLED:
            raise ValidationError('Auto-renew is available only for memberships.')
        if integer_amount(data.get('renewal_price', '-1')) != tier.price_in_paise:
            raise ValidationError(
                'The membership price changed. Review the renewal amount before paying.'
            )
        renewal_consent_at = timezone.now()
    return_post = None
    if data.get('return_post_id'):
        if not tier:
            raise ValidationError('A post must match the selected membership.')
        return_post = Post.objects.published().get(
            pk=integer_amount(data['return_post_id']), tier=tier, creator=tier.creator
        )

    creator = (tier or product).creator
    if data.get('payment_method') == 'wallet':
        result = wallet.purchase(
            email,
            creator,
            data.get('request_key'),
            tier=tier,
            product=product,
            expected_amount=integer_amount(data.get('expected_amount', '-1')),
            renewal_consent_at=renewal_consent_at,
        )
    else:
        result = create_checkout_transaction(
            creator,
            email,
            tier=tier,
            product=product,
            renewal_consent_at=renewal_consent_at,
        )
    if return_post:
        result['transaction'].return_post = return_post
        result['transaction'].save(update_fields=['return_post'])
    return result


def confirm_payment(email, data):
    order_id, payment_id, signature = (
        data.get(key) for key in ('razorpay_order_id', 'razorpay_payment_id', 'razorpay_signature')
    )
    if not isinstance(order_id, str) or not order_id:
        raise ValidationError('Missing payment verification details.')
    topup = WalletTopUp.objects.select_related('wallet__buyer').filter(order_id=order_id).first()
    if topup and topup.wallet.buyer.email != email:
        raise WalletTopUp.DoesNotExist

    signature_error = 'Invalid wallet funding signature.' if topup else 'Invalid payment signature.'
    if not all(isinstance(value, str) and value for value in (payment_id, signature)):
        raise ValidationError(signature_error if topup else 'Missing payment verification details.')
    record = topup or Transaction.objects.get(gateway_transaction_id=order_id, buyer_email=email)
    gateway = RazorpayGateway()
    if not topup:
        gateway.require_config()
    if not verify_signature(
        f'{order_id}|{payment_id}'.encode(), signature, settings.RAZORPAY_KEY_SECRET
    ):
        raise ValidationError(signature_error)
    payment = gateway.fetch_payment(payment_id)
    if payment.get('status') == 'authorized':
        return record, True
    if topup:
        return wallet.reconcile_topup(topup, payment), False
    return process_successful_payment(order_id, payment), False
