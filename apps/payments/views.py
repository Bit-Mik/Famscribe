import hashlib
import json
import logging

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from apps.common.security import buyer_email, rate_limit
from apps.products.models import MembershipTier, DigitalProduct
from apps.payments.gateway import RazorpayGateway, GatewayUnavailable, verify_signature
from apps.payments.models import Transaction, GatewayEvent, MembershipPeriod
from apps.payments.services import create_checkout_transaction, process_successful_payment, record_refund, record_failure, reconcile_transfers
from django.utils import timezone

logger = logging.getLogger(__name__)


def request_data(request):
    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        if request.content_type == 'application/json':
            raise ValidationError('Invalid JSON request.')
        data = request.POST
    if not hasattr(data, 'get'):
        raise ValidationError('Invalid request.')
    return data


def checkout_response(result):
    txn = result['transaction']
    return {'is_free': result['is_free'], 'transaction_id': txn.pk, 'order_id': txn.gateway_transaction_id,
        'razorpay_key_id': settings.RAZORPAY_KEY_ID, 'amount': txn.total_amount_paid, 'currency': txn.currency,
        'name': txn.creator.user.get_full_name() or txn.creator.user.username, 'description': txn.item_title}


@require_POST
def initiate_checkout_view(request):
    email = buyer_email(request)
    if not email:
        return JsonResponse({'error': 'Verify your email before purchasing.', 'signin_required': True}, status=401)
    if not rate_limit('checkout', email, limit=30, seconds=300):
        return JsonResponse({'error': 'Please wait before trying again.'}, status=429)
    try:
        data = request_data(request)
        if bool(data.get('tier_id')) == bool(data.get('product_id')):
            raise ValidationError('Select one product or membership.')
        tier = get_object_or_404(MembershipTier, pk=data['tier_id']) if data.get('tier_id') else None
        product = get_object_or_404(DigitalProduct, pk=data['product_id']) if data.get('product_id') else None
        result = create_checkout_transaction((tier or product).creator, email, tier=tier, product=product)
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
        return JsonResponse({'error': 'Sign in with your verified email.'}, status=401)
    if not rate_limit('payment-verification', email, 60, 300):
        return JsonResponse({'error': 'Please wait before checking another payment.'}, status=429)
    try:
        data = request_data(request)
        order_id, payment_id, signature = (data.get(key) for key in ('razorpay_order_id', 'razorpay_payment_id', 'razorpay_signature'))
        if not all(isinstance(value, str) and value for value in (order_id, payment_id, signature)):
            raise ValidationError('Missing payment verification details.')
        txn = get_object_or_404(Transaction, gateway_transaction_id=order_id, buyer_email=email)
        gateway = RazorpayGateway()
        gateway.require_config()
        if not verify_signature(f'{txn.gateway_transaction_id}|{payment_id}'.encode(), signature, settings.RAZORPAY_KEY_SECRET):
            return JsonResponse({'error': 'Invalid payment signature.'}, status=400)
        payment = gateway.fetch_payment(payment_id)
        if payment.get('status') == 'authorized':
            return JsonResponse({'success': False, 'pending': True, 'message': 'Payment capture is pending. Check your purchases shortly.'}, status=202)
        txn = process_successful_payment(order_id, payment)
        if txn.status != Transaction.Status.SUCCESSFUL:
            return JsonResponse({'error': 'This payment is refunded or disputed.'}, status=409)
        return JsonResponse({'success': True, 'transaction_id': txn.pk, 'reference_id': str(txn.reference_id)})
    except ValidationError as error:
        return JsonResponse({'error': error.messages[0]}, status=400)
    except GatewayUnavailable:
        return JsonResponse({'error': 'Verification is temporarily unavailable. Your payment will be reconciled.'}, status=503)


@csrf_exempt
@require_POST
def razorpay_webhook_view(request):
    body = request.body
    signature = request.headers.get('X-Razorpay-Signature', '')
    secrets = [settings.RAZORPAY_WEBHOOK_SECRET, settings.RAZORPAY_X_WEBHOOK_SECRET]
    if not any(verify_signature(body, signature, secret) for secret in secrets if secret and not secret.startswith('dummy')):
        return HttpResponse('Invalid signature', status=400)
    try:
        payload = json.loads(body)
        if not isinstance(payload, dict) or not isinstance(payload.get('payload', {}), dict):
            raise ValueError
        event = payload.get('event', '')
        event_id = request.headers.get('X-Razorpay-Event-Id') or hashlib.sha256(body).hexdigest()
        if len(event_id) > 255 or not isinstance(event, str) or not event or len(event) > 100:
            raise ValueError
        with transaction.atomic():
            _, created = GatewayEvent.objects.get_or_create(event_id=event_id, defaults={'event_type': event})
            if created:
                handle_gateway_event(event, payload.get('payload', {}))
        return HttpResponse('OK')
    except (json.JSONDecodeError, ValueError, TypeError, KeyError, ValidationError):
        return HttpResponse('Invalid event', status=400)
    except GatewayUnavailable:
        return HttpResponse('Provider unavailable', status=503)
    except Exception:
        logger.exception('Gateway event processing failed')
        return HttpResponse('Please retry', status=500)


def handle_gateway_event(event, payload):
    def entity(name):
        value = payload.get(name, {})
        result = value.get('entity', {}) if isinstance(value, dict) else {}
        if not isinstance(result, dict):
            raise ValidationError('Invalid event entity.')
        return result
    if event in {'payment.captured', 'payment.failed'}:
        payment = entity('payment')
        order_id = payment.get('order_id')
        if not order_id or not Transaction.objects.filter(gateway_transaction_id=order_id).exists():
            return
        if event == 'payment.captured':
            process_successful_payment(order_id, payment)
        else:
            record_failure(order_id)
    elif event in {'refund.processed', 'payment.refunded'}:
        payment = entity('payment')
        payment_id = payment.get('id') or entity('refund').get('payment_id')
        txn = Transaction.objects.filter(gateway_payment_id=payment_id).first() if payment_id else None
        if payment_id:
            confirmed = RazorpayGateway().fetch_payment(payment_id)
            if confirmed.get('id') != payment_id:
                raise ValidationError('Refund payment identity does not match.')
            if not txn:
                order_id = confirmed.get('order_id')
                if Transaction.objects.filter(gateway_transaction_id=order_id).exists():
                    txn = process_successful_payment(order_id, confirmed)
            if txn:
                if confirmed.get('order_id') != txn.gateway_transaction_id or confirmed.get('amount') != txn.total_amount_paid or confirmed.get('currency') != txn.currency:
                    raise ValidationError('Refund details do not match the payment.')
                record_refund(txn, confirmed.get('amount_refunded', 0))
    elif event.startswith('payment.dispute.'):
        payment_id = entity('dispute').get('payment_id')
        txn = Transaction.objects.filter(gateway_payment_id=payment_id).first() if payment_id else None
        if not txn and payment_id:
            confirmed = RazorpayGateway().fetch_payment(payment_id)
            if confirmed.get('id') != payment_id:
                raise ValidationError('Disputed payment identity does not match.')
            order_id = confirmed.get('order_id')
            if Transaction.objects.filter(gateway_transaction_id=order_id).exists():
                txn = process_successful_payment(order_id, confirmed)
        if txn:
            from apps.common.security import creator_write_lock
            with creator_write_lock(txn.creator_id):
                txn.refresh_from_db()
                if entity('dispute').get('status') == 'won' and not txn.refunded_amount:
                    txn.status = Transaction.Status.SUCCESSFUL
                    txn.save(update_fields=['status', 'updated_at'])
                else:
                    txn.status = Transaction.Status.DISPUTED
                    txn.save(update_fields=['status', 'updated_at'])
    elif event in {'account.activated', 'account.instantly_verified'}:
        # Manual identity review and payout-bank verification are separate requirements.
        pass
    elif event == 'fund_account.validation.completed':
        from apps.accounts.services import apply_bank_verification
        apply_bank_verification(entity('fund_account.validation'))
    elif event.startswith('payout.'):
        from apps.analytics.services import apply_payout_status
        apply_payout_status(entity('payout'))
    elif event in {'transfer.processed', 'transfer.reversed'}:
        transfer = entity('transfer')
        txn = Transaction.objects.filter(gateway_payment_id=transfer.get('source')).first()
        if txn:
            from apps.common.security import creator_write_lock
            with creator_write_lock(txn.creator_id):
                transferred = reconcile_transfers(txn.gateway_payment_id, txn.total_amount_paid)
                Transaction.objects.filter(pk=txn.pk).update(transferred_amount=transferred)
