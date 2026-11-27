"""Prepaid site credit. All balance changes and purchases have an idempotent ledger entry."""

from contextlib import contextmanager
from uuid import UUID

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.accounts.models import BuyerIdentity
from apps.common.security import creator_write_lock, normalize_email
from apps.payments.gateway import GatewayUnavailable, RazorpayGateway, is_test_mode
from apps.payments.models import (
    MembershipPeriod,
    Transaction,
    Wallet,
    WalletAllocation,
    WalletEntry,
    WalletSubscription,
    WalletTopUp,
)
from apps.payments.services import (
    active_memberships,
    calculate_fees,
    deliver_paid_message,
    grant_membership,
)


def require_wallet():
    if not settings.WALLET_ENABLED:
        raise ValidationError('Wallet payments are not available yet.')


def wallet_for(email):
    buyer = BuyerIdentity.objects.get(email=normalize_email(email), verified_at__isnull=False)
    wallet, _ = Wallet.objects.get_or_create(
        buyer=buyer, defaults={'is_demo': getattr(settings, 'IS_DEMO', False)}
    )
    if wallet.is_demo != getattr(settings, 'IS_DEMO', False):
        raise ValidationError('This wallet belongs to a different environment.')
    return wallet


@contextmanager
def wallet_lock(wallet):
    with transaction.atomic():
        Wallet.objects.filter(pk=wallet.pk).update(revision=F('revision') + 1)
        yield Wallet.objects.select_for_update().get(pk=wallet.pk)


def entry(wallet, amount, key, description, purchase=None, topup=None):
    existing = WalletEntry.objects.filter(wallet=wallet, event_key=key).first()
    if existing:
        return existing
    wallet.balance_paise += amount
    wallet.save(update_fields=['balance_paise'])
    return WalletEntry.objects.create(
        wallet=wallet,
        amount_paise=amount,
        balance_after=wallet.balance_paise,
        event_key=key,
        description=description[:255],
        purchase=purchase,
        topup=topup,
    )


def funding_used(topup):
    used = 0
    for allocation in topup.allocations.select_related('purchase'):
        prior = sum(
            WalletAllocation.objects.filter(
                purchase=allocation.purchase, pk__lt=allocation.pk
            ).values_list('amount_paise', flat=True)
        )
        returned = min(allocation.amount_paise, max(0, allocation.purchase.refunded_amount - prior))
        used += allocation.amount_paise - returned
    return used


def reconcile_allocated_purchases(topup):
    for txn in Transaction.objects.filter(wallet_allocations__topup=topup).distinct():
        with creator_write_lock(txn.creator_id):
            txn.refresh_from_db()
            valid = all(
                a.topup.status in {'confirmed', 'refunded'}
                and funding_used(a.topup) <= a.topup.credited_paise
                for a in txn.wallet_allocations.select_related('topup')
            )
            if not txn.refunded_amount:
                txn.status = 'successful' if valid else 'disputed'
            txn.funds_reconciled = valid and not topup.wallet.is_demo
            txn.save(update_fields=['status', 'funds_reconciled', 'updated_at'])


def start_topup(email, amount, request_key, demo=False):
    require_wallet()
    key = UUID(str(request_key))
    if type(amount) is not int or not 1000 <= amount <= 200000:
        raise ValidationError('Add between ₹10 and ₹2,000 at a time.')
    wallet = wallet_for(email)
    if demo and not (wallet.is_demo and getattr(settings, 'IS_DEMO', False)):
        raise ValidationError('Sample funds are available only in the local demo.')
    if wallet.is_demo and not demo:
        raise ValidationError('Use sample funds in this demo.')
    if not demo and is_test_mode():
        raise ValidationError('Test payments cannot fund a real wallet. Use the local demo wallet.')
    with wallet_lock(wallet) as locked:
        topup = WalletTopUp.objects.filter(wallet=locked, request_key=key).first()
        if topup:
            if topup.amount_paise != amount:
                raise ValidationError(
                    'This funding request has a different amount. Start a new request.'
                )
            return topup
        if locked.frozen:
            raise ValidationError('Your wallet is under review. Contact support.')
        topup = WalletTopUp.objects.create(wallet=locked, amount_paise=amount, request_key=key)
        if demo:
            topup.status, topup.credited_paise, topup.captured_at = (
                'confirmed',
                amount,
                timezone.now(),
            )
            entry(locked, amount, f'topup:{topup.pk}:credit', 'Sample funds added', topup=topup)
        else:
            order = RazorpayGateway().create_order(amount, str(topup.reference))
            if (
                not order.get('id')
                or order.get('amount') != amount
                or order.get('currency') != 'INR'
            ):
                raise GatewayUnavailable('Invalid funding order.')
            topup.order_id = order['id']
        topup.save()
        return topup


def reconcile_topup(topup, payment=None, disputed=None):
    if topup.wallet.is_demo or not topup.order_id:
        raise ValidationError('This funding request has no provider order.')
    if is_test_mode():
        raise ValidationError('Test payments cannot credit a real wallet.')
    if payment is None:
        if topup.payment_id:
            payment = RazorpayGateway().fetch_payment(topup.payment_id)
        else:
            payment = next(
                (
                    p
                    for p in RazorpayGateway().order_payments(topup.order_id)
                    if p.get('status') in {'captured', 'refunded'}
                ),
                None,
            )
    if (
        not isinstance(payment, dict)
        or payment.get('order_id') != topup.order_id
        or payment.get('amount') != topup.amount_paise
        or payment.get('currency') != 'INR'
        or not payment.get('id')
        or payment.get('status') not in {'captured', 'refunded'}
    ):
        raise ValidationError('Wallet funding is not confirmed for this order and amount.')
    refund = payment.get('amount_refunded', 0)
    if type(refund) is not int or not 0 <= refund <= topup.amount_paise:
        raise ValidationError('Invalid funding refund amount.')
    if payment['status'] == 'refunded' and refund != topup.amount_paise:
        raise ValidationError('Fully refunded funding must include the full refund amount.')
    with wallet_lock(topup.wallet) as locked:
        topup.refresh_from_db()
        if topup.payment_id and topup.payment_id != payment['id']:
            raise ValidationError('A different payment settled this funding request.')
        was_disputed = topup.status == 'disputed'
        blocked = was_disputed if disputed is None else disputed
        # Refunds are cumulative and can never be undone by an older callback.
        refund = max(refund, topup.refunded_paise)
        target = 0 if blocked else topup.amount_paise - refund
        if delta := target - topup.credited_paise:
            entry(
                locked,
                delta,
                f'topup:{topup.pk}:revision:{locked.revision}',
                'Wallet funding adjustment' if topup.captured_at else 'Funds added',
                topup=topup,
            )
        topup.payment_id, topup.credited_paise = payment['id'], target
        topup.refunded_paise = refund
        topup.captured_at = topup.captured_at or timezone.now()
        topup.status = 'disputed' if blocked else 'refunded' if refund else 'confirmed'
        topup.save()
        # A chargeback after spending may create debt. Never silently mint replacement funds.
        if blocked:
            locked.frozen = True
            locked.save(update_fields=['frozen'])
        reconcile_allocated_purchases(topup)
        return topup


def purchase(
    email,
    creator,
    request_key,
    *,
    tier=None,
    product=None,
    message_body=None,
    expected_amount=None,
    renewal_consent_at=None,
):
    require_wallet()
    wallet = wallet_for(email)
    key = 'purchase:' + str(UUID(str(request_key)))
    with wallet_lock(wallet) as locked, creator_write_lock(creator.pk) as current:
        previous = (
            WalletEntry.objects.select_related('purchase')
            .filter(wallet=locked, event_key=key)
            .first()
        )
        if previous:
            txn = previous.purchase
            if txn.status != 'successful':
                raise ValidationError(
                    'This purchase is refunded or under review. Open its purchase details.'
                )
            if (
                txn.creator_id != creator.pk
                or txn.tier_id != getattr(tier, 'pk', None)
                or txn.product_id != getattr(product, 'pk', None)
                or txn.message_body != (message_body or '').strip()
            ):
                raise ValidationError(
                    'This request has already been used for a different purchase.'
                )
            return {'is_free': True, 'transaction': txn, 'paid_with_wallet': True}
        if (
            sum([tier is not None, product is not None, message_body is not None]) != 1
            or not current.is_available
        ):
            raise ValidationError('Select one available item.')
        item = tier or product
        if item:
            item.refresh_from_db()
            if not item.is_active or item.creator_id != current.pk:
                raise ValidationError('This item is unavailable.')
            price, title = item.price_in_paise, item.title
            kind = 'membership' if tier else 'product'
        else:
            body = (message_body or '').strip()
            if not current.is_chat_enabled or not body or len(body) > 2000:
                raise ValidationError('This message is unavailable or invalid.')
            price = (
                0 if active_memberships(email, current).exists() else current.chat_price_in_paise
            )
            title, kind = 'Direct message', 'messaging'
        if expected_amount is not None and price != expected_amount:
            raise ValidationError('The price changed. Review it before paying.')
        if price <= 0:
            raise ValidationError('This item is free. Use its free checkout or send action.')
        if not current.is_kyc_verified:
            raise ValidationError(
                'This creator must complete verification before accepting payments.'
            )
        if locked.frozen or locked.balance_paise < price:
            raise ValidationError(
                'Your wallet cannot cover this payment. Add funds or choose another payment method.'
            )
        lots = []
        needed = price
        for topup in locked.topups.filter(
            status__in=['confirmed', 'refunded'], credited_paise__gt=0
        ).order_by('pk'):
            available = max(0, topup.credited_paise - funding_used(topup))
            allocated = min(needed, available)
            if allocated:
                lots.append((topup, allocated))
                needed -= allocated
            if needed == 0:
                break
        if needed:
            raise ValidationError(
                'Wallet funding needs review before it can be spent. Contact support.'
            )
        fees = calculate_fees(price)
        txn = Transaction.objects.create(
            creator=current,
            buyer_email=normalize_email(email),
            tier=tier,
            product=product,
            transaction_type=kind,
            item_title=title,
            message_body=(message_body or '').strip(),
            total_amount_paid=price,
            platform_fee_taken=fees['platform_fee'],
            creator_earnings=fees['creator_earnings'],
            payment_source='wallet',
            status='successful',
            captured_at=timezone.now(),
            funds_reconciled=not locked.is_demo,
            wallet_renewal_consent_at=renewal_consent_at if tier else None,
        )
        entry(locked, -price, key, title, purchase=txn)
        WalletAllocation.objects.bulk_create(
            [
                WalletAllocation(purchase=txn, topup=topup, amount_paise=amount)
                for topup, amount in lots
            ]
        )
        grant_membership(txn)
        deliver_paid_message(txn)
        from apps.payments.renewals import queue_activation

        queue_activation(txn)
        return {'is_free': True, 'transaction': txn, 'paid_with_wallet': True}


def refund_purchase(txn, cumulative_amount):
    debit = WalletEntry.objects.filter(purchase=txn, amount_paise__lt=0).first()
    if not debit:
        raise ValidationError('Wallet debit is missing for this purchase.')
    with wallet_lock(debit.wallet) as locked:
        already = sum(
            WalletEntry.objects.filter(purchase=txn, amount_paise__gt=0).values_list(
                'amount_paise', flat=True
            )
        )
        if cumulative_amount > already:
            entry(
                locked,
                cumulative_amount - already,
                f'refund:{txn.pk}:{cumulative_amount}',
                'Purchase refunded to wallet',
                purchase=txn,
            )


def cancel_subscription(email, tier, *, end_access=False):
    email = normalize_email(email)
    current_wallet = wallet_for(email)
    with wallet_lock(current_wallet) as locked, creator_write_lock(tier.creator_id):
        now = timezone.now()
        if end_access:
            MembershipPeriod.objects.filter(
                tier=tier, buyer_email=email, revoked_at__isnull=True
            ).update(revoked_at=now)
        cancelled = {
            'enabled': False,
            'message': 'Auto-renew is off because membership access was ended.'
            if end_access
            else 'Auto-renew is off.',
            'consent_at': now,
        }
        # Retain withdrawal even before capture creates the first subscription.
        WalletSubscription.objects.update_or_create(
            wallet=locked,
            tier=tier,
            defaults=cancelled,
            create_defaults={
                **cancelled,
                'authorised_price_paise': tier.price_in_paise,
                'next_due_at': now,
            },
        )


def set_subscription(email, tier, enabled, approved_price=None, *, consent_at=None):
    if not enabled:
        return cancel_subscription(email, tier)
    require_wallet()
    wallet = wallet_for(email)
    with wallet_lock(wallet) as locked, creator_write_lock(tier.creator_id):
        tier.refresh_from_db()
        period = (
            MembershipPeriod.objects.filter(
                buyer_email=email,
                tier=tier,
                revoked_at__isnull=True,
                transaction__status='successful',
                transaction__captured_at__isnull=False,
                expires_at__gt=timezone.now(),
            )
            .order_by('-expires_at')
            .first()
        )
        if (
            not period
            or not tier.is_active
            or not tier.creator.is_available
            or tier.price_in_paise < 0
            or approved_price != tier.price_in_paise
        ):
            raise ValidationError(
                'Join an available membership and confirm its current price before enabling auto-renew.'
            )
        WalletSubscription.objects.update_or_create(
            wallet=locked,
            tier=tier,
            defaults={
                'enabled': True,
                'authorised_price_paise': tier.price_in_paise,
                'next_due_at': period.expires_at,
                'consent_at': consent_at or timezone.now(),
                'message': '',
            },
        )


def renew_subscription(subscription_id):
    require_wallet()
    initial = WalletSubscription.objects.select_related('tier__creator', 'wallet__buyer').get(
        pk=subscription_id
    )
    if initial.wallet.is_demo != getattr(settings, 'IS_DEMO', False):
        raise ValidationError('This wallet belongs to a different environment.')
    with wallet_lock(initial.wallet) as locked, creator_write_lock(initial.tier.creator_id):
        sub = (
            WalletSubscription.objects.select_for_update()
            .select_related('tier__creator', 'wallet__buyer')
            .get(pk=subscription_id)
        )
        if not sub.enabled or sub.next_due_at > timezone.now():
            return False
        period = (
            MembershipPeriod.objects.filter(
                tier=sub.tier,
                buyer_email=sub.wallet.buyer.email,
                revoked_at__isnull=True,
                transaction__status='successful',
                transaction__captured_at__isnull=False,
                expires_at__gt=timezone.now(),
            )
            .order_by('-expires_at')
            .first()
        )
        if period:
            sub.next_due_at = period.expires_at
            sub.save(update_fields=['next_due_at'])
            return False
        if (
            not sub.tier.is_active
            or not sub.tier.creator.is_available
            or (sub.tier.price_in_paise > 0 and not sub.tier.creator.is_kyc_verified)
            or sub.tier.price_in_paise < 0
            or sub.tier.price_in_paise > sub.authorised_price_paise
        ):
            sub.enabled = False
            sub.message = 'Auto-renew stopped. The membership or its authorised price changed.'
            sub.save(update_fields=['enabled', 'message'])
            return False
        if locked.frozen or locked.balance_paise < sub.tier.price_in_paise:
            sub.enabled = False
            sub.message = 'Auto-renew stopped because the wallet could not cover it. Add funds and renew manually.'
            sub.save(update_fields=['enabled', 'message'])
            return False
        from uuid import NAMESPACE_URL, uuid5

        key = uuid5(NAMESPACE_URL, f'famscribe-renew:{sub.pk}:{sub.next_due_at.isoformat()}')
        if sub.tier.price_in_paise == 0:
            from apps.payments.services import create_checkout_transaction

            result = create_checkout_transaction(
                sub.tier.creator, sub.wallet.buyer.email, tier=sub.tier
            )
        else:
            result = purchase(
                sub.wallet.buyer.email,
                sub.tier.creator,
                key,
                tier=sub.tier,
                expected_amount=sub.tier.price_in_paise,
            )
        sub.next_due_at = result['transaction'].membership_period.expires_at
        sub.message = (
            'Free membership renewed.'
            if sub.tier.price_in_paise == 0
            else 'Renewed from your wallet.'
        )
        sub.save(update_fields=['next_due_at', 'message'])
        return True
