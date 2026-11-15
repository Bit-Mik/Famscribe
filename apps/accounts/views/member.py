from urllib.parse import urlencode

from django.contrib import messages
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from apps.common.security import buyer_email
from apps.payments.models import MembershipPeriod, Transaction, WalletSubscription
from apps.products.models import MembershipTier


@require_GET
def buyer_settings_view(request):
    email = buyer_email(request)
    if not email:
        return redirect(reverse('accounts:buyer_signin') + '?' + urlencode({'next': request.path}))
    txns = (
        Transaction.objects.filter(buyer_email=email)
        .select_related('creator__user', 'tier', 'product', 'membership_period')
        .order_by('-created_at', '-pk')
    )
    successful = txns.filter(status=Transaction.Status.SUCCESSFUL, captured_at__isnull=False)
    memberships = Paginator(txns.filter(tier__isnull=False), 20).get_page(
        request.GET.get('memberships_page')
    )
    memberships.object_list = list(memberships.object_list)
    renewals = {
        sub.tier_id: sub
        for sub in WalletSubscription.objects.filter(
            wallet__buyer__email=email, tier_id__in=[txn.tier_id for txn in memberships]
        )
    }
    for txn in memberships:
        txn.wallet_renewal = renewals.get(txn.tier_id)
    return render(
        request,
        'accounts/buyer_settings.html',
        {
            'buyer_email': email,
            'memberships': memberships,
            'products': Paginator(successful.filter(product__isnull=False), 20).get_page(
                request.GET.get('products_page')
            ),
            'transactions': Paginator(txns, 30).get_page(request.GET.get('page')),
        },
    )


@require_POST
def cancel_membership_view(request, tier_id):
    email = buyer_email(request)
    if not email:
        return JsonResponse({'error': 'Sign in first.'}, status=401)
    from apps.common.security import creator_write_lock
    from apps.payments.models import WalletSubscription

    tier = get_object_or_404(MembershipTier, pk=tier_id)
    with creator_write_lock(tier.creator_id):
        MembershipPeriod.objects.filter(
            tier_id=tier_id, buyer_email=email, revoked_at__isnull=True
        ).update(revoked_at=timezone.now())
        WalletSubscription.objects.filter(tier_id=tier_id, wallet__buyer__email=email).update(
            enabled=False,
            message='Auto-renew is off because membership access was ended.',
            consent_at=timezone.now(),
        )
    messages.success(
        request, 'Membership access ended. You can purchase a new period whenever you choose.'
    )
    return redirect('accounts:buyer_settings')
