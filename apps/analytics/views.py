from django.shortcuts import render, redirect
from apps.common.security import creator_required
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.views.decorators.http import require_POST

from apps.analytics import services
from apps.analytics.models import Payout
from apps.common.utils import money_to_paise
from django.core.paginator import Paginator
import uuid


@creator_required
def dashboard_overview_view(request):
    """Creator Command Center & Executive Overview Dashboard."""
    creator = request.creator
    context = services.get_dashboard_overview(creator)
    return render(request, 'analytics/dashboard_overview.html', context)


@creator_required
def earnings_view(request):
    """Dashboard view for creator earnings and breakdown."""
    creator = request.creator
    summary = services.get_creator_earnings_summary(creator)
    payout_info = services.get_payout_balance(creator)
    chart_data = services.get_daily_chart_data(creator, days=7)

    context = {
        'total_earnings': summary['all_time_inr'],
        'this_month': summary['this_month_inr'],
        'available_balance': payout_info['available_balance_inr'],
        'active_subscribers': summary['active_subscribers'],
        'memberships_earnings': summary['memberships_inr'],
        'products_earnings': summary['products_inr'],
        'messaging_earnings': summary['messaging_inr'],
        'recent_transactions': summary['recent_transactions'],
        'chart_data': chart_data,
    }
    return render(request, 'analytics/dashboard_earnings.html', context)


@creator_required
def payouts_view(request):
    """Dashboard view for Payouts and withdrawal requests."""
    creator = request.creator
    payout_info = services.get_payout_balance(creator)
    payouts = Paginator(Payout.objects.filter(creator=creator).order_by('-requested_at'), 30).get_page(request.GET.get('page'))
    bank_account = getattr(creator, 'bank_account', None)

    context = {
        'payout_ready': payout_info['available_balance_inr'],
        'total_earned': payout_info['total_earned_inr'],
        'claimed_payouts': payout_info['claimed_payouts_inr'],
        'can_request_payout': payout_info['can_request_payout'],
        'min_payout_inr': payout_info['min_payout_inr'],
        'payouts': payouts,
        'bank_account': bank_account,
        'payout_reference': str(uuid.uuid4()),
        'page_obj': payouts,
    }
    return render(request, 'analytics/dashboard_payouts.html', context)


@creator_required
@require_POST
def request_payout_view(request):
    """Handles creator withdrawal request submission."""
    creator = request.creator

    try:
        amount_paise = money_to_paise(request.POST.get('amount', ''))
        payout = services.request_payout(creator, amount_paise, request.POST.get('notes', ''), request.POST.get('reference_id'))
        messages.success(request, f'Payout request #{payout.pk} reserved successfully.')
    except ValidationError as error:
        messages.error(request, error.messages[0])
    return redirect('analytics:payouts')


@creator_required
def audience_view(request):
    """Dashboard view for audience and membership subscribers."""
    creator = request.creator
    stats = services.get_audience_stats(creator)

    context = {
        'active_members': stats['active_members'],
        'mrr': stats['mrr_inr'],
        'total_plans': stats['total_plans'],
        'tiers': stats['tiers'],
        'recent_members': stats['recent_members'],
    }
    return render(request, 'analytics/dashboard_audience.html', context)


@creator_required
def analytics_view(request):
    """Aggregated analytics dashboard."""
    creator = request.creator
    summary = services.get_creator_earnings_summary(creator)
    payout_info = services.get_payout_balance(creator)
    audience = services.get_audience_stats(creator)
    chart_data = services.get_daily_chart_data(creator, days=7)

    context = {
        'all_time_earnings': summary['all_time_inr'],
        'payout_ready': payout_info['available_balance_inr'],
        'this_month': summary['this_month_inr'],
        'paid_members': audience['active_members'],
        'mrr': audience['mrr_inr'],
        'memberships_earnings': summary['memberships_inr'],
        'products_earnings': summary['products_inr'],
        'messaging_earnings': summary['messaging_inr'],
        'recent_subscribers': audience['recent_members'][:5],
        'chart_data': chart_data,
    }
    return render(request, 'analytics/dashboard_analytics.html', context)
