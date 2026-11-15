from django.conf import settings
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.common.http import request_data
from apps.common.security import buyer_email, rate_limit
from apps.payments.gateway import GatewayUnavailable, RazorpayGateway, verify_signature
from apps.payments.models import Transaction
from apps.payments.presentation import checkout_response
from apps.payments.services import create_checkout_transaction, process_successful_payment
from apps.payments.webhooks import razorpay_webhook_view as razorpay_webhook_view
from apps.products.models import DigitalProduct, MembershipTier


@require_POST
def initiate_checkout_view(request):
    email = buyer_email(request)
    if not email:
        return JsonResponse(
            {'error': 'Sign in to complete your purchase.', 'signin_required': True}, status=401
        )
    if not rate_limit('checkout', email, limit=30, seconds=300):
        return JsonResponse({'error': 'Please wait before trying again.'}, status=429)
    try:
        data = request_data(request)
        if bool(data.get('tier_id')) == bool(data.get('product_id')):
            raise ValidationError('Select one product or membership.')
        tier = (
            get_object_or_404(MembershipTier, pk=data['tier_id']) if data.get('tier_id') else None
        )
        product = (
            get_object_or_404(DigitalProduct, pk=data['product_id'])
            if data.get('product_id')
            else None
        )
        renewal_consent_at = None
        if data.get('auto_renew') == 'yes':
            if not tier or not settings.WALLET_ENABLED:
                raise ValidationError('Auto-renew is available only for memberships.')
            if int(data.get('renewal_price', '-1')) != tier.price_in_paise:
                raise ValidationError(
                    'The membership price changed. Review the renewal amount before paying.'
                )
            renewal_consent_at = timezone.now()
        return_post = None
        if data.get('return_post_id'):
            from apps.content.models import Post

            if not tier:
                raise ValidationError('A post must match the selected membership.')
            return_post = get_object_or_404(
                Post, pk=data['return_post_id'], tier=tier, creator=tier.creator
            )
        if data.get('payment_method') == 'wallet':
            from apps.payments.wallet import purchase

            result = purchase(
                email,
                (tier or product).creator,
                data.get('request_key'),
                tier=tier,
                product=product,
                expected_amount=int(data.get('expected_amount', '-1')),
                renewal_consent_at=renewal_consent_at,
            )
        else:
            result = create_checkout_transaction(
                (tier or product).creator,
                email,
                tier=tier,
                product=product,
                renewal_consent_at=renewal_consent_at,
            )
        if return_post:
            result['transaction'].return_post = return_post
            result['transaction'].save(update_fields=['return_post'])
        return JsonResponse(checkout_response(result))
    except (ValidationError, ValueError, TypeError) as error:
        message = error.messages[0] if isinstance(error, ValidationError) else 'Invalid item.'
        return JsonResponse({'error': message}, status=400)
    except GatewayUnavailable:
        return JsonResponse({'error': 'Payments are temporarily unavailable.'}, status=503)


@require_POST
def verify_payment_view(request):
    email = buyer_email(request)
    if not email:
        return JsonResponse(
            {'error': 'Sign in to check your payment.', 'signin_required': True}, status=401
        )
    if not rate_limit('payment-verification', email, 60, 300):
        return JsonResponse({'error': 'Please wait before checking another payment.'}, status=429)
    try:
        data = request_data(request)
        from apps.payments.models import WalletTopUp

        if (
            WalletTopUp.objects.filter(order_id=data.get('razorpay_order_id'))
            .exclude(order_id='')
            .exists()
        ):
            from apps.payments.wallet_views import verify_funding

            return verify_funding(request, data)
        order_id, payment_id, signature = (
            data.get(key)
            for key in ('razorpay_order_id', 'razorpay_payment_id', 'razorpay_signature')
        )
        if not all(isinstance(value, str) and value for value in (order_id, payment_id, signature)):
            raise ValidationError('Missing payment verification details.')
        txn = get_object_or_404(Transaction, gateway_transaction_id=order_id, buyer_email=email)
        gateway = RazorpayGateway()
        gateway.require_config()
        if not verify_signature(
            f'{txn.gateway_transaction_id}|{payment_id}'.encode(),
            signature,
            settings.RAZORPAY_KEY_SECRET,
        ):
            return JsonResponse({'error': 'Invalid payment signature.'}, status=400)
        payment = gateway.fetch_payment(payment_id)
        if payment.get('status') == 'authorized':
            return JsonResponse(
                {
                    'success': False,
                    'pending': True,
                    'message': 'Payment capture is pending. Check your purchases shortly.',
                },
                status=202,
            )
        txn = process_successful_payment(order_id, payment)
        if txn.status != Transaction.Status.SUCCESSFUL:
            return JsonResponse({'error': 'This payment is refunded or disputed.'}, status=409)
        return JsonResponse(
            {'success': True, 'transaction_id': txn.pk, 'reference_id': str(txn.reference_id)}
        )
    except ValidationError as error:
        return JsonResponse({'error': error.messages[0]}, status=400)
    except GatewayUnavailable:
        return JsonResponse(
            {'error': 'Verification is temporarily unavailable. Your payment will be reconciled.'},
            status=503,
        )
