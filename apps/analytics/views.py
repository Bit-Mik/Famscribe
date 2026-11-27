import uuid

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from apps.analytics import services
from apps.analytics.models import Payout
from apps.common.security import creator_required
from apps.common.utils import money_to_paise


@creator_required
def dashboard_overview_view(request):
    """Creator Command Center & Executive Overview Dashboard."""
    creator = request.creator
    context = services.get_dashboard_overview(creator)
    from apps.accounts.onboarding import setup_checklist

    context['setup'] = setup_checklist(creator)
    context.update(bank_details_context(creator))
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
    return render(request, 'analytics/dashboard_payouts.html', payouts_context(request))


def payouts_context(request):
    """Dashboard view for Payouts and withdrawal requests."""
    creator = request.creator
    payout_info = services.get_payout_balance(creator)
    payouts = Paginator(
        Payout.objects.filter(creator=creator).order_by('-requested_at'), 30
    ).get_page(request.GET.get('page'))
    bank_account = getattr(creator, 'bank_account', None)
    requirement = (
        'Complete identity review'
        if not creator.is_kyc_verified
        else 'Add bank details'
        if not bank_account
        else 'Bank review pending'
        if bank_account.review_status == 'pending'
        else 'Update your bank details'
        if bank_account.review_status == 'rejected'
        else 'Bank check pending'
        if not bank_account.is_payout_ready
        else f'Min. ₹{payout_info["min_payout_inr"]:.0f} required'
        if payout_info['available_balance_paise'] < payout_info['min_payout_inr'] * 100
        else 'Payouts are not available yet'
    )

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
        'payout_requirement': requirement,
    }
    context.update(bank_details_context(creator))
    return context


def bank_details_context(creator):
    from apps.accounts.bank_status import get_bank_status
    from apps.accounts.forms import BankAccountForm

    bank_account = getattr(creator, 'bank_account', None)
    bank_form = BankAccountForm(
        initial={
            'account_holder_name': bank_account.account_holder_name,
            'ifsc_code': bank_account.ifsc_code,
            'bank_name': bank_account.bank_name,
            'branch_name': bank_account.branch_name,
            'account_type': bank_account.account_type,
        }
        if bank_account
        else {}
    )
    return {
        'bank_account': bank_account,
        'bank_status': get_bank_status(bank_account),
        'bank_form': bank_form,
        'bank_reviews': bank_account.reviews.all()[:5] if bank_account else [],
    }


@creator_required
@require_POST
def request_payout_view(request):
    """Handles creator withdrawal request submission."""
    creator = request.creator

    try:
        amount_paise = money_to_paise(request.POST.get('amount', ''))
        payout = services.request_payout(
            creator, amount_paise, request.POST.get('notes', ''), request.POST.get('reference_id')
        )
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
        'active_members': audience['active_members'],
        'mrr': audience['mrr_inr'],
        'memberships_earnings': summary['memberships_inr'],
        'products_earnings': summary['products_inr'],
        'messaging_earnings': summary['messaging_inr'],
        'recent_subscribers': audience['recent_members'][:5],
        'chart_data': chart_data,
    }
    return render(request, 'analytics/dashboard_analytics.html', context)
