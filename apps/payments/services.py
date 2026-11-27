from datetime import datetime, timedelta
from datetime import timezone as datetime_timezone

from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.common.security import creator_write_lock, normalize_email
from apps.common.utils import validate_price
from apps.payments.gateway import GatewayUnavailable, RazorpayGateway, is_test_mode
from apps.payments.models import MembershipPeriod, Transaction

PLATFORM_FEE_PERCENT = 15


def calculate_fees(total_amount_paise):
    if not isinstance(total_amount_paise, int) or total_amount_paise <= 0:
        raise ValueError('Transaction amount must be positive.')
    fee = total_amount_paise * PLATFORM_FEE_PERCENT // 100
    return {'platform_fee': fee, 'creator_earnings': total_amount_paise - fee}


def active_memberships(email, creator=None):
    now = timezone.now()
    periods = MembershipPeriod.objects.filter(
        buyer_email=normalize_email(email),
        starts_at__lte=now,
        expires_at__gt=now,
        revoked_at__isnull=True,
        transaction__status=Transaction.Status.SUCCESSFUL,
        transaction__captured_at__isnull=False,
    )
    return periods.filter(creator=creator) if creator else periods


def grant_membership(txn):
    """Compute periods in capture order, including delayed historical reconciliation."""
    if not txn.tier_id:
        return
    previous_end = None
    transactions = Transaction.objects.filter(
        tier_id=txn.tier_id,
        buyer_email=txn.buyer_email,
        status=Transaction.Status.SUCCESSFUL,
        captured_at__isnull=False,
    ).order_by('captured_at', 'pk')
    for purchase in transactions:
        period = MembershipPeriod.objects.filter(transaction=purchase).first()
        if period and period.revoked_at:
            continue
        start = max(purchase.captured_at, previous_end) if previous_end else purchase.captured_at
        end = start + timedelta(days=30)
        if period:
            if period.starts_at != start or period.expires_at != end:
                period.starts_at, period.expires_at = start, end
                period.save(update_fields=['starts_at', 'expires_at'])
        else:
            MembershipPeriod.objects.create(
                transaction=purchase,
                creator_id=purchase.creator_id,
                tier_id=purchase.tier_id,
                buyer_email=purchase.buyer_email,
                starts_at=start,
                expires_at=end,
            )
        previous_end = end


def create_checkout_transaction(
    creator, buyer_email, tier=None, product=None, message_body=None, *, renewal_consent_at=None
):
    email = normalize_email(buyer_email)
    if sum([tier is not None, product is not None, message_body is not None]) != 1:
        raise ValidationError('Select exactly one item to purchase.')
    item = tier or product
    if item and (not item.is_active or item.creator_id != creator.pk):
        raise ValidationError('This item is unavailable.')
    if not creator.is_available:
        raise ValidationError('This creator is unavailable.')
    if message_body is not None:
        if not creator.is_chat_enabled or not message_body.strip() or len(message_body) > 2000:
            raise ValidationError('Chat is unavailable or the message is invalid.')
        price = 0 if active_memberships(email, creator).exists() else creator.chat_price_in_paise
        kind = Transaction.TransactionType.MESSAGING
        title = 'Direct message'
    else:
        price = item.price_in_paise
        kind = (
            Transaction.TransactionType.MEMBERSHIP if tier else Transaction.TransactionType.PRODUCT
        )
        title = item.title
    validate_price(price)
    if price and not creator.is_kyc_verified:
        raise ValidationError('This creator must complete verification before accepting payments.')
    gateway = RazorpayGateway()
    if price:
        gateway.require_config()
    fees = calculate_fees(price) if price else {'platform_fee': 0, 'creator_earnings': 0}
    txn = Transaction.objects.create(
        creator=creator,
        buyer_email=email,
        tier=tier,
        product=product,
        transaction_type=kind,
        item_title=title,
        total_amount_paid=price,
        platform_fee_taken=fees['platform_fee'],
        creator_earnings=fees['creator_earnings'],
        message_body=(message_body or '').strip(),
        wallet_renewal_consent_at=renewal_consent_at if tier else None,
        is_test_payment=bool(price and is_test_mode()),
    )
    if price == 0:
        with creator_write_lock(creator.pk):
            txn.status = Transaction.Status.SUCCESSFUL
            txn.captured_at = timezone.now()
            txn.funds_reconciled = True
            txn.save(update_fields=['status', 'captured_at', 'funds_reconciled', 'updated_at'])
            grant_membership(txn)
            deliver_paid_message(txn)
        from apps.payments.renewals import queue_activation

        queue_activation(txn)
        return {'is_free': True, 'transaction': txn}
    try:
        order = gateway.create_order(price, str(txn.reference_id))
        if not order.get('id') or order.get('amount') != price or order.get('currency') != 'INR':
            raise GatewayUnavailable('Payment provider returned an invalid order.')
        txn.gateway_transaction_id = order['id']
        txn.save(update_fields=['gateway_transaction_id', 'updated_at'])
    except GatewayUnavailable:
        txn.status = Transaction.Status.FAILED
        txn.failure_reason = 'Order creation failed; no checkout was issued.'
        txn.save(update_fields=['status', 'failure_reason', 'updated_at'])
        raise
    return {'is_free': False, 'transaction': txn}


def deliver_paid_message(txn):
    if txn.transaction_type != Transaction.TransactionType.MESSAGING or not txn.message_body:
        return
    from apps.chat.models import ChatMessage
    from apps.chat.services import get_or_create_thread, post_chat_message

    if not ChatMessage.objects.filter(transaction=txn).exists():
        thread = get_or_create_thread(txn.creator, txn.buyer_email)
        post_chat_message(
            thread,
            ChatMessage.Sender.BUYER,
            txn.message_body,
            payment_transaction=txn,
            is_paid=True,
        )


def reconcile_transfers(payment_id, total):
    transfers = RazorpayGateway().payment_transfers(payment_id)
    if not isinstance(transfers, list) or any(not isinstance(item, dict) for item in transfers):
        raise ValidationError('Invalid transfer data.')
    value = 0
    for item in transfers:
        amount, reversed_amount = item.get('amount', 0), item.get('amount_reversed', 0)
        if (
            type(amount) is not int
            or type(reversed_amount) is not int
            or not 0 <= reversed_amount <= amount
        ):
            raise ValidationError('Invalid transfer amount.')
        if item.get('status') in {'processed', 'pending', 'created'}:
            value += amount - reversed_amount
    if not 0 <= value <= total:
        raise ValidationError('Transfers exceed the payment amount.')
    return value


def process_successful_payment(gateway_transaction_id, payment=None):
    initial = Transaction.objects.get(gateway_transaction_id=gateway_transaction_id)
    if payment is None:
        items = RazorpayGateway().order_payments(gateway_transaction_id)
        payment = next(
            (item for item in items if item.get('status') in {'captured', 'refunded'}), None
        )
    if (
        not isinstance(payment, dict)
        or payment.get('order_id') != initial.gateway_transaction_id
        or payment.get('status') not in {'captured', 'refunded'}
        or payment.get('amount') != initial.total_amount_paid
        or payment.get('currency') != initial.currency
        or not isinstance(payment.get('id'), str)
        or not payment['id']
    ):
        raise ValidationError('Payment has not been captured for this order and amount.')
    refunded = payment.get('amount_refunded', 0)
    if type(refunded) is not int or not 0 <= refunded <= initial.total_amount_paid:
        raise ValidationError('Invalid cumulative refund amount.')
    try:
        timestamp = payment.get('captured_at') or payment.get('created_at')
        captured_at = (
            datetime.fromtimestamp(timestamp, datetime_timezone.utc)
            if timestamp
            else initial.created_at
        )
    except (TypeError, ValueError, OverflowError, OSError):
        raise ValidationError('Invalid payment timestamp.')
    with creator_write_lock(initial.creator_id):
        txn = Transaction.objects.select_for_update().get(pk=initial.pk)
        if txn.gateway_payment_id and txn.gateway_payment_id != payment['id']:
            raise ValidationError('A different payment already settled this order.')
        txn.gateway_payment_id = payment['id']
        txn.captured_at = txn.captured_at or captured_at
        # Persist the mode so a later configuration change cannot make test funds payable.
        txn.is_test_payment = txn.is_test_payment or is_test_mode()
        txn.funds_reconciled = not txn.is_test_payment
        if settings.RAZORPAY_ROUTE_ENABLED:
            txn.transferred_amount = reconcile_transfers(payment['id'], txn.total_amount_paid)
        # With Route disabled, keep any recorded legacy transfer deduction intact.
        if txn.status not in {Transaction.Status.REFUNDED, Transaction.Status.DISPUTED}:
            txn.status = Transaction.Status.SUCCESSFUL
        txn.failure_reason = ''
        txn.save(
            update_fields=[
                'status',
                'gateway_payment_id',
                'captured_at',
                'funds_reconciled',
                'is_test_payment',
                'transferred_amount',
                'failure_reason',
                'updated_at',
            ]
        )
        if txn.status == Transaction.Status.SUCCESSFUL:
            grant_membership(txn)
            if not refunded:
                deliver_paid_message(txn)
        if refunded:
            record_refund(txn, refunded)
    from apps.payments.renewals import queue_activation

    if not refunded:
        queue_activation(txn)
    return txn


def record_refund(txn, refunded_amount):
    if txn.payment_source == 'wallet':
        from apps.payments.models import WalletEntry
        from apps.payments.wallet import wallet_lock

        debit = WalletEntry.objects.get(purchase=txn, amount_paise__lt=0)
        with wallet_lock(debit.wallet):
            return _record_refund(txn, refunded_amount)
    return _record_refund(txn, refunded_amount)


def _record_refund(txn, refunded_amount):
    if not isinstance(refunded_amount, int) or not 0 < refunded_amount <= txn.total_amount_paid:
        raise ValidationError('Invalid refund amount.')
    with creator_write_lock(txn.creator_id):
        txn.refresh_from_db()
        txn.refunded_amount = max(txn.refunded_amount, refunded_amount)
        txn.status = Transaction.Status.REFUNDED
        txn.save(update_fields=['refunded_amount', 'status', 'updated_at'])
        from apps.payments.models import WalletSubscription

        WalletSubscription.objects.filter(
            wallet__buyer__email=txn.buyer_email, tier_id=txn.tier_id
        ).update(enabled=False, message='Auto-renew stopped after a refund.')
        if txn.payment_source == 'wallet':
            from apps.payments.wallet import refund_purchase

            refund_purchase(txn, txn.refunded_amount)
        MembershipPeriod.objects.filter(transaction=txn, revoked_at__isnull=True).update(
            revoked_at=timezone.now()
        )
        grant_membership(txn)


def record_failure(order_id):
    Transaction.objects.filter(gateway_transaction_id=order_id, captured_at__isnull=True).update(
        status=Transaction.Status.FAILED, failure_reason='Payment failed.'
    )
