from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.chat.models import ChatMessage, ChatThread
from apps.common.security import normalize_email
from apps.payments.models import Transaction
from apps.payments.services import active_memberships, create_checkout_transaction


def get_or_create_thread(creator, buyer_email, buyer_name=''):
    email = normalize_email(buyer_email)
    thread, _ = ChatThread.objects.get_or_create(
        creator=creator, buyer_email=email, defaults={'buyer_name': buyer_name.strip()[:100]}
    )
    return thread


def is_buyer_exempt_from_chat_fee(creator, buyer_email):
    return creator.chat_price_in_paise == 0 or active_memberships(buyer_email, creator).exists()


def get_message_cost_paise(creator, buyer_email):
    return 0 if is_buyer_exempt_from_chat_fee(creator, buyer_email) else creator.chat_price_in_paise


def send_buyer_message(creator, email, data):
    if data.get('transaction_id'):
        raise ValidationError('Message delivery is completed by the verified payment service.')
    body = data.get('body', '').strip()
    if not body or len(body) > 2000:
        raise ValidationError('Messages must contain 1–2000 characters.')
    if get_message_cost_paise(creator, email) > 0:
        if data.get('payment_method') == 'wallet':
            from apps.payments.wallet import purchase

            return None, purchase(
                email,
                creator,
                data.get('request_key'),
                message_body=body,
                expected_amount=int(data.get('expected_amount', '-1')),
            )
        return None, create_checkout_transaction(creator, email, message_body=body)

    with transaction.atomic():
        thread = get_or_create_thread(creator, email, data.get('buyer_name', ''))
        post_chat_message(thread, ChatMessage.Sender.BUYER, body)
    return thread, None


@transaction.atomic
def post_chat_message(thread, sender_type, body, payment_transaction=None, is_paid=False):
    body = body.strip()
    if not body or len(body) > 2000 or sender_type not in ChatMessage.Sender.values:
        raise ValidationError('Messages must contain 1–2000 characters.')
    if sender_type == ChatMessage.Sender.BUYER:
        if payment_transaction:
            txn = payment_transaction
            if (
                txn.status != Transaction.Status.SUCCESSFUL
                or txn.captured_at is None
                or txn.creator_id != thread.creator_id
                or txn.buyer_email != thread.buyer_email
                or txn.transaction_type != Transaction.TransactionType.MESSAGING
                or txn.message_body != body
            ):
                raise ValidationError('This payment cannot fund this message.')
            if ChatMessage.objects.filter(transaction=txn).exists():
                raise ValidationError('This payment has already funded a message.')
        elif (
            not thread.creator.is_chat_enabled
            or get_message_cost_paise(thread.creator, thread.buyer_email) != 0
        ):
            raise ValidationError('A captured payment is required for this message.')
    # Serialize inserts for this thread so polling by ID cannot skip an earlier commit.
    ChatThread.objects.filter(pk=thread.pk).update(updated_at=timezone.now())
    return ChatMessage.objects.create(
        thread=thread,
        sender_type=sender_type,
        body=body,
        transaction=payment_transaction,
        is_paid=bool(payment_transaction),
    )


def mark_thread_read(thread, reader_type):
    opposite = ChatMessage.Sender.BUYER if reader_type == 'creator' else ChatMessage.Sender.CREATOR
    thread.messages.filter(sender_type=opposite, is_read=False).update(is_read=True)
