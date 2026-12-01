from urllib.parse import urlencode
from uuid import uuid4

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.common.security import buyer_email, rate_limit
from apps.common.utils import money_to_paise
from apps.payments import wallet
from apps.payments.forms import FundingForm
from apps.payments.gateway import GatewayUnavailable
from apps.payments.models import WalletTopUp
from apps.products.models import MembershipTier


def member_email(request):
    email = buyer_email(request)
    if not email:
        from apps.accounts.account_modes import member_email_for_creator, signed_in_creator
        from apps.accounts.services import establish_buyer_session

        user = signed_in_creator(request)
        if user and (email := member_email_for_creator(user)):
            establish_buyer_session(
                request, email, authenticated_at=request.session.get('creator_authenticated_at', 0)
            )
    return email


def signin(request):
    return redirect(reverse('accounts:buyer_signin') + '?' + urlencode({'next': request.path}))


@never_cache
def home(request):
    email = member_email(request)
    if not email:
        return signin(request)
    current = wallet.wallet_for(email)
    form = FundingForm(request.POST or None, initial={'amount': 500, 'request_key': uuid4()})
    if request.method == 'POST' and form.is_valid():
        try:
            if not rate_limit('wallet-fund', email, 10, 3600):
                raise ValidationError('Please wait before adding more funds.')
            wallet.start_topup(
                email,
                money_to_paise(form.cleaned_data['amount']),
                form.cleaned_data['request_key'],
                demo=True,
            )
        except (ValidationError, ValueError) as error:
            form.add_error(
                None, error.messages[0] if isinstance(error, ValidationError) else str(error)
            )
        else:
            messages.success(request, 'Sample funds added to your demo wallet.')
            return redirect('wallet:home')
    return render(
        request,
        'payments/wallet.html',
        {
            'wallet': current,
            'funding_form': form,
            'wallet_enabled': settings.WALLET_ENABLED,
            'wallet_demo': current.is_demo,
            'entries': Paginator(current.entries.select_related('purchase', 'topup'), 25).get_page(
                request.GET.get('page')
            ),
            'subscriptions': current.subscriptions.select_related('tier__creator').order_by('-pk'),
            'topups': current.topups.order_by('-pk')[:20],
        },
    )


@never_cache
def topup_status(request, reference):
    email = member_email(request)
    if not email:
        return signin(request)
    topup = get_object_or_404(WalletTopUp, reference=reference, wallet__buyer__email=email)
    return render(request, 'payments/wallet_topup.html', {'topup': topup})


@require_POST
def recheck_topup(request, reference):
    email = buyer_email(request)
    if not email:
        return signin(request)
    topup = get_object_or_404(WalletTopUp, reference=reference, wallet__buyer__email=email)
    try:
        if not rate_limit('wallet-recheck', email, 10, 300):
            raise ValidationError('Please wait before checking again.')
        wallet.reconcile_topup(topup)
        messages.success(request, 'Funding status checked.')
    except (ValidationError, GatewayUnavailable):
        messages.info(
            request,
            'Funding is not confirmed yet. Check this request before trying another payment.',
        )
    return redirect('wallet:topup', reference=reference)


@require_POST
def subscription(request, tier_id):
    email = buyer_email(request)
    if not email:
        return signin(request)
    tier = get_object_or_404(MembershipTier, pk=tier_id)
    try:
        enabled = request.POST.get('enabled') == 'yes'
        if enabled and request.POST.get('consent') != 'yes':
            raise ValidationError('Confirm the renewal amount and terms first.')
        wallet.set_subscription(email, tier, enabled, int(request.POST.get('price', '0')))
        messages.success(
            request,
            'Wallet auto-renew is on.'
            if enabled
            else 'Wallet auto-renew is off. Current access continues until expiry.',
        )
    except (ValidationError, ValueError) as error:
        messages.error(
            request,
            error.messages[0] if isinstance(error, ValidationError) else 'Invalid renewal request.',
        )
    return redirect('wallet:home')
