from datetime import timedelta
from uuid import UUID

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db.models import BigIntegerField, Count, F, Q, Sum
from django.db.models.functions import Cast, TruncDate
from django.utils import timezone

from apps.analytics.models import Payout
from apps.common.security import creator_write_lock
from apps.payments.gateway import GatewayRejected, GatewayUnavailable, RazorpayGateway
from apps.payments.models import MembershipPeriod, Transaction

MIN_PAYOUT_PAISE = 50000


def confirmed_transactions(creator):
    return Transaction.objects.filter(
        creator=creator,
        captured_at__isnull=False,
        funds_reconciled=True,
        is_test_payment=False,
        status__in=[Transaction.Status.SUCCESSFUL, Transaction.Status.REFUNDED],
        total_amount_paid__gt=0,
    ).annotate(
        net_earnings=F('creator_earnings')
        - Cast(
            (
                Cast(F('creator_earnings'), BigIntegerField()) * F('refunded_amount')
                + F('total_amount_paid')
                - 1
            )
            / F('total_amount_paid'),
            BigIntegerField(),
        )
    )


def current_periods(creator):
    now = timezone.now()
    return MembershipPeriod.objects.filter(
        creator=creator,
        starts_at__lte=now,
        expires_at__gt=now,
        revoked_at__isnull=True,
        transaction__status=Transaction.Status.SUCCESSFUL,
        transaction__captured_at__isnull=False,
    )


def get_creator_earnings_summary(creator):
    txns = confirmed_transactions(creator)
    totals = txns.aggregate(
        all_time=Sum('net_earnings'),
        memberships=Sum('net_earnings', filter=Q(transaction_type='membership')),
        products=Sum('net_earnings', filter=Q(transaction_type='product')),
        messaging=Sum('net_earnings', filter=Q(transaction_type='messaging')),
    )
    month_start = timezone.localtime().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return {
        'all_time_inr': (totals['all_time'] or 0) / 100,
        'this_month_inr': (
            txns.filter(captured_at__gte=month_start).aggregate(total=Sum('net_earnings'))['total']
            or 0
        )
        / 100,
        'memberships_inr': (totals['memberships'] or 0) / 100,
        'products_inr': (totals['products'] or 0) / 100,
        'messaging_inr': (totals['messaging'] or 0) / 100,
        'active_subscribers': current_periods(creator).values('buyer_email').distinct().count(),
        'recent_transactions': txns.select_related('tier', 'product').order_by('-captured_at')[:10],
    }


def get_payout_balance(creator):
    totals = confirmed_transactions(creator).aggregate(
        earned=Sum('net_earnings'), transferred=Sum('transferred_amount')
    )
    earned = totals['earned'] or 0
    transferred = (
        Transaction.objects.filter(creator=creator, is_test_payment=False).aggregate(
            total=Sum('transferred_amount')
        )['total']
        or 0
    )
    claimed = (
        Payout.objects.filter(
            creator=creator, status__in=['requested', 'processing', 'completed']
        ).aggregate(total=Sum('amount_in_paise'))['total']
        or 0
    )
    available = max(0, earned - transferred - claimed)
    bank = getattr(creator, 'bank_account', None)
    ready = settings.PAYOUTS_ENABLED and creator.is_kyc_verified and bank and bank.is_payout_ready
    return {
        'total_earned_inr': earned / 100,
        'claimed_payouts_inr': claimed / 100,
        'transferred_inr': transferred / 100,
        'available_balance_paise': available,
        'available_balance_inr': available / 100,
        'min_payout_inr': MIN_PAYOUT_PAISE / 100,
        'can_request_payout': bool(ready and available >= MIN_PAYOUT_PAISE),
    }


def request_payout(creator, amount_in_paise, notes='', reference_id=None):
    if not isinstance(amount_in_paise, int) or amount_in_paise < MIN_PAYOUT_PAISE:
        raise ValidationError('Minimum payout amount is ₹500.00.')
    with creator_write_lock(creator.pk) as locked:
        bank = getattr(locked, 'bank_account', None)
        if (
            not settings.PAYOUTS_ENABLED
            or not locked.is_kyc_verified
            or not bank
            or not bank.is_payout_ready
        ):
            raise ValidationError(
                'Approved bank details, identity verification and a completed bank check are required for payouts.'
            )
        if not all(
            [
                settings.RAZORPAY_X_KEY_ID,
                settings.RAZORPAY_X_KEY_SECRET,
                settings.RAZORPAY_X_ACCOUNT_NUMBER,
            ]
        ):
            raise ValidationError('The payout service is not configured.')
        existing = None
        if reference_id:
            try:
                reference_id = UUID(str(reference_id))
            except ValueError:
                raise ValidationError('Invalid payout request reference.')
            existing = Payout.objects.filter(reference_id=reference_id).first()
        if existing:
            if existing.creator_id != creator.pk or existing.amount_in_paise != amount_in_paise:
                raise ValidationError('This request reference has already been used.')
            return existing
        info = get_payout_balance(locked)
        if amount_in_paise > info['available_balance_paise']:
            raise ValidationError('Requested amount exceeds available balance.')
        values = {
            'creator': locked,
            'amount_in_paise': amount_in_paise,
            'notes': notes.strip()[:1000],
            'fund_account_id': bank.fund_account_id,
        }
        if reference_id:
            values['reference_id'] = reference_id
        return Payout.objects.create(**values)


def apply_payout_status(entity):
    payout_id = entity.get('id')
    if not payout_id:
        return
    payout = Payout.objects.filter(razorpay_payout_id=payout_id).first()
    if not payout and entity.get('reference_id'):
        try:
            payout = Payout.objects.filter(
                reference_id=UUID(entity['reference_id']), status='processing'
            ).first()
        except (ValueError, TypeError):
            return
    if not payout:
        return
    if payout.razorpay_payout_id and payout.razorpay_payout_id != payout_id:
        raise ValidationError('Provider payout ID does not match this request.')
    if (
        entity.get('amount') != payout.amount_in_paise
        or entity.get('currency') != 'INR'
        or entity.get('fund_account_id') != payout.fund_account_id
    ):
        raise ValidationError('Payout details do not match the reserved request.')
    with creator_write_lock(payout.creator_id):
        payout.refresh_from_db()
        state = entity.get('status')
        if payout.status == Payout.Status.FAILED:
            return
        if payout.status == Payout.Status.COMPLETED and state != 'reversed':
            return
        if state == 'processed':
            payout.status = Payout.Status.COMPLETED
            payout.completed_at = timezone.now()
        elif state in {'failed', 'rejected', 'cancelled', 'reversed'}:
            payout.status = Payout.Status.FAILED
            payout.failure_reason = 'Provider reported ' + state
        elif state in {'queued', 'pending', 'processing'}:
            payout.status = Payout.Status.PROCESSING
        else:
            raise ValidationError('Unknown payout status.')
        payout.razorpay_payout_id = payout_id
        payout.save()


def execute_payout(payout_id):
    payout = Payout.objects.select_related('creator').get(pk=payout_id)
    with creator_write_lock(payout.creator_id):
        payout.refresh_from_db()
        if payout.status not in {Payout.Status.REQUESTED, Payout.Status.PROCESSING}:
            return payout
        bank = getattr(payout.creator, 'bank_account', None)
        if (
            not settings.PAYOUTS_ENABLED
            or not payout.creator.is_kyc_verified
            or not bank
            or not bank.is_payout_ready
            or bank.fund_account_id != payout.fund_account_id
        ):
            raise ValidationError('Payout verification must be current before disbursement.')
        # Re-evaluate refunds/transfers since reservation without releasing this claim.
        earned = (
            confirmed_transactions(payout.creator).aggregate(total=Sum('net_earnings'))['total']
            or 0
        )
        transferred = (
            Transaction.objects.filter(creator=payout.creator).aggregate(
                total=Sum('transferred_amount')
            )['total']
            or 0
        )
        claims = (
            Payout.objects.filter(
                creator=payout.creator, status__in=['requested', 'processing', 'completed']
            ).aggregate(total=Sum('amount_in_paise'))['total']
            or 0
        )
        if (
            not payout.razorpay_payout_id
            and payout.status == Payout.Status.REQUESTED
            and claims + transferred > earned
        ):
            raise ValidationError(
                'Balance changed after reservation. Reconcile refunds before payout execution.'
            )
        payout.status = Payout.Status.PROCESSING
        payout.save(update_fields=['status'])
    if not payout.razorpay_payout_id and timezone.now() - payout.requested_at > timedelta(days=6):
        raise ValidationError(
            'This unresolved payout requires provider investigation before retrying.'
        )
    gateway = RazorpayGateway(payouts=True)
    try:
        entity = (
            gateway.request(
                'GET',
                'payouts/'
                + __import__('urllib.parse', fromlist=['quote']).quote(
                    payout.razorpay_payout_id, safe=''
                ),
            )
            if payout.razorpay_payout_id
            else gateway.create_payout(payout)
        )
        apply_payout_status(entity)
    except GatewayRejected:
        Payout.objects.filter(pk=payout.pk, razorpay_payout_id='').update(
            status=Payout.Status.FAILED, failure_reason='The provider rejected this payout.'
        )
        raise
    except GatewayUnavailable:
        Payout.objects.filter(pk=payout.pk).update(
            failure_reason='Confirmation pending; retry uses the same provider idempotency key.'
        )
        raise
    payout.refresh_from_db()
    return payout


def get_audience_stats(creator):
    periods = current_periods(creator)
    active = periods.values('buyer_email').distinct().count()
    # Fixed-term memberships are not automatic recurring subscriptions.
    value = sum(
        row['tier__price_in_paise']
        for row in periods.values('tier_id', 'buyer_email', 'tier__price_in_paise').distinct()
    )
    tiers = creator.tiers.annotate(
        active_subscribers=Count(
            'membership_periods__buyer_email',
            distinct=True,
            filter=Q(
                membership_periods__starts_at__lte=timezone.now(),
                membership_periods__expires_at__gt=timezone.now(),
                membership_periods__revoked_at__isnull=True,
                membership_periods__transaction__status='successful',
                membership_periods__transaction__captured_at__isnull=False,
            ),
        )
    )
    members = (
        Transaction.objects.filter(pk__in=periods.values('transaction_id'))
        .select_related('tier', 'creator')
        .order_by('-captured_at')[:10]
    )
    return {
        'active_members': active,
        'mrr_inr': value / 100,
        'total_plans': tiers.filter(is_active=True).count(),
        'tiers': tiers,
        'recent_members': members,
    }


def get_daily_chart_data(creator, days=7):
    today = timezone.localdate()
    start = today - timedelta(days=days - 1)
    groups = (
        confirmed_transactions(creator)
        .filter(captured_at__date__gte=start)
        .annotate(day=TruncDate('captured_at', tzinfo=timezone.get_current_timezone()))
        .values('day')
        .annotate(total=Sum('net_earnings'))
    )
    totals = {row['day']: row['total'] for row in groups}
    data = []
    for offset in range(days):
        day = start + timedelta(days=offset)
        data.append(
            {
                'date': day.strftime('%b %d'),
                'label': 'Today' if day == today else day.strftime('%a'),
                'amount_inr': totals.get(day, 0) / 100,
            }
        )
    maximum = max([row['amount_inr'] for row in data] + [1])
    for row in data:
        row['height_pct'] = int(row['amount_inr'] / maximum * 100)
    return data


def get_dashboard_overview(creator):
    """Aggregates high-level metrics for the executive Creator Dashboard overview."""
    earnings = get_creator_earnings_summary(creator)
    available_balance = get_payout_balance(creator)
    audience = get_audience_stats(creator)
    daily_chart = get_daily_chart_data(creator, days=7)

    # Product sales count
    products_sold_count = Transaction.objects.filter(
        creator=creator,
        product__isnull=False,
        status=Transaction.Status.SUCCESSFUL,
        captured_at__isnull=False,
    ).count()

    active_products_count = creator.products.filter(is_active=True).count()
    active_tiers_count = creator.tiers.filter(is_active=True).count()

    # Recent threads and message count
    threads = creator.chat_threads.all()
    threads_count = threads.count()
    recent_threads = threads.order_by('-updated_at')[:3]

    # Recent posts
    recent_posts = creator.posts.published().order_by('-created_at')[:3]

    # Bank account
    bank_account = getattr(creator, 'bank_account', None)

    return {
        'creator': creator,
        'earnings': earnings,
        'available_balance': available_balance,
        'audience': audience,
        'daily_chart': daily_chart,
        'products_sold_count': products_sold_count,
        'active_products_count': active_products_count,
        'active_tiers_count': active_tiers_count,
        'threads_count': threads_count,
        'recent_threads': recent_threads,
        'recent_posts': recent_posts,
        'bank_account': bank_account,
        'recent_transactions': earnings['recent_transactions'][:5],
    }
