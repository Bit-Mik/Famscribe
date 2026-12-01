"""HTTP adapters for checkout, payment confirmation, and wallet funding."""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.http import Http404, JsonResponse
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.common.http import request_data
from apps.common.security import buyer_email, rate_limit
from apps.common.utils import money_to_paise
from apps.content.models import Post
from apps.payments import checkout, wallet
from apps.payments.forms import FundingForm
from apps.payments.gateway import GatewayUnavailable
from apps.payments.models import Transaction, WalletTopUp
from apps.payments.presentation import checkout_response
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
        return JsonResponse(
            checkout_response(checkout.start_checkout(email, request_data(request)))
        )
    except (DigitalProduct.DoesNotExist, MembershipTier.DoesNotExist, Post.DoesNotExist):
        raise Http404 from None
    except (ValidationError, ValueError, TypeError, OverflowError) as error:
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
        record, awaiting_capture = checkout.confirm_payment(email, request_data(request))
    except (Transaction.DoesNotExist, WalletTopUp.DoesNotExist):
        raise Http404 from None
    except ValidationError as error:
        return JsonResponse({'error': error.messages[0]}, status=400)
    except GatewayUnavailable:
        return JsonResponse(
            {'error': 'Verification is temporarily unavailable. Your payment will be reconciled.'},
            status=503,
        )

    if isinstance(record, WalletTopUp):
        if awaiting_capture:
            return JsonResponse(
                {'pending': True, 'message': 'Funding is awaiting capture.'}, status=202
            )
        return JsonResponse({'success': record.status == 'confirmed'})
    if awaiting_capture:
        return JsonResponse(
            {
                'success': False,
                'pending': True,
                'message': 'Payment capture is pending. Check your purchases shortly.',
            },
            status=202,
        )
    if record.status != Transaction.Status.SUCCESSFUL:
        return JsonResponse({'error': 'This payment is refunded or disputed.'}, status=409)
    return JsonResponse(
        {'success': True, 'transaction_id': record.pk, 'reference_id': str(record.reference_id)}
    )


@require_POST
def start_funding_view(request):
    email = buyer_email(request)
    if not email:
        return JsonResponse({'error': 'Sign in before adding funds.'}, status=401)
    if not rate_limit('wallet-fund', email, 10, 3600):
        return JsonResponse({'error': 'Please wait before adding more funds.'}, status=429)
    try:
        form = FundingForm(request_data(request))
        if not form.is_valid():
            raise ValidationError('Enter an amount between ₹10 and ₹2,000.')
        topup = wallet.start_topup(
            email, money_to_paise(form.cleaned_data['amount']), form.cleaned_data['request_key']
        )
    except (ValidationError, ValueError) as error:
        message = (
            error.messages[0] if isinstance(error, ValidationError) else 'Invalid funding request.'
        )
        return JsonResponse({'error': message}, status=400)
    except GatewayUnavailable:
        return JsonResponse(
            {'error': 'Funding is unavailable. Your wallet has not been credited.'}, status=503
        )
    if topup.status == 'confirmed':
        return JsonResponse({'is_free': True, 'access_url': reverse('wallet:home')})
    return JsonResponse(
        {
            'is_free': False,
            'order_id': topup.order_id,
            'amount': topup.amount_paise,
            'currency': 'INR',
            'name': 'Famscribe wallet',
            'description': 'Add prepaid Famscribe credit',
            'razorpay_key_id': settings.RAZORPAY_KEY_ID,
            'access_url': reverse('wallet:home'),
            'status_url': reverse('wallet:topup', args=[topup.reference]),
        }
    )
