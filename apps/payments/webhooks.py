import hashlib
import json
import logging

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from apps.payments.gateway import GatewayUnavailable, RazorpayGateway, verify_signature
from apps.payments.models import GatewayEvent, Transaction
from apps.payments.services import (
    process_successful_payment,
    reconcile_transfers,
    record_failure,
    record_refund,
)

logger = logging.getLogger(__name__)


@csrf_exempt
@require_POST
def razorpay_webhook_view(request):
    body = request.body
    signature = request.headers.get('X-Razorpay-Signature', '')
    secrets = [settings.RAZORPAY_WEBHOOK_SECRET, settings.RAZORPAY_X_WEBHOOK_SECRET]
    if not any(
        verify_signature(body, signature, secret)
        for secret in secrets
        if secret and not secret.startswith('dummy')
    ):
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
            _, created = GatewayEvent.objects.get_or_create(
                event_id=event_id, defaults={'event_type': event}
            )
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

    if event in {
        'payment.captured',
        'payment.failed',
        'refund.processed',
        'payment.refunded',
    } or event.startswith('payment.dispute.'):
        from apps.payments.models import WalletTopUp
        from apps.payments.wallet import reconcile_topup

        payment = entity('payment')
        payment_id = (
            payment.get('id')
            or entity('refund').get('payment_id')
            or entity('dispute').get('payment_id')
        )
        order_id = payment.get('order_id')
        topup = (
            WalletTopUp.objects.filter(order_id=order_id).exclude(order_id='').first()
            if order_id
            else None
        )
        if not topup and payment_id:
            topup = WalletTopUp.objects.filter(payment_id=payment_id).exclude(payment_id='').first()
        if (
            not topup
            and payment_id
            and event not in {'payment.captured', 'payment.failed'}
            and not Transaction.objects.filter(gateway_payment_id=payment_id).exists()
        ):
            known = RazorpayGateway().fetch_payment(payment_id)
            topup = (
                WalletTopUp.objects.filter(order_id=known.get('order_id'))
                .exclude(order_id='')
                .first()
            )
            if topup:
                payment = known
        if topup:
            if event == 'payment.failed':
                WalletTopUp.objects.filter(pk=topup.pk, captured_at__isnull=True).update(
                    status='failed'
                )
            else:
                if event != 'payment.captured':
                    payment = RazorpayGateway().fetch_payment(payment_id)
                if payment.get('id') != payment_id:
                    raise ValidationError('Wallet funding payment identity does not match.')
                reconcile_topup(
                    topup,
                    payment,
                    disputed=entity('dispute').get('status') != 'won'
                    if event.startswith('payment.dispute.')
                    else None,
                )
            return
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
        txn = (
            Transaction.objects.filter(gateway_payment_id=payment_id).first()
            if payment_id
            else None
        )
        if payment_id:
            confirmed = RazorpayGateway().fetch_payment(payment_id)
            if confirmed.get('id') != payment_id:
                raise ValidationError('Refund payment identity does not match.')
            if not txn:
                order_id = confirmed.get('order_id')
                if Transaction.objects.filter(gateway_transaction_id=order_id).exists():
                    txn = process_successful_payment(order_id, confirmed)
            if txn:
                if (
                    confirmed.get('order_id') != txn.gateway_transaction_id
                    or confirmed.get('amount') != txn.total_amount_paid
                    or confirmed.get('currency') != txn.currency
                ):
                    raise ValidationError('Refund details do not match the payment.')
                record_refund(txn, confirmed.get('amount_refunded', 0))
    elif event.startswith('payment.dispute.'):
        payment_id = entity('dispute').get('payment_id')
        txn = (
            Transaction.objects.filter(gateway_payment_id=payment_id).first()
            if payment_id
            else None
        )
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
