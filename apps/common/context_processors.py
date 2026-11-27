from apps.common.security import buyer_email


def identity(request):
    from apps.accounts.authentication.auth0 import enabled as auth0_enabled
    from apps.accounts.authentication.google import enabled

    pages = {
        'analytics:dashboard_root': 'Overview',
        'analytics:payouts': 'Payouts',
        'analytics:audience': 'Audience',
        'analytics:earnings': 'Earnings',
        'analytics:analytics': 'Analytics',
        'accounts:settings_dashboard': 'Settings',
        'accounts:kyc_onboarding': 'Identity verification',
        'accounts:kyc_mock_submit': 'Identity verification',
        'accounts:add_bank_account': 'Payouts',
        'content:post_list': 'Posts & content',
        'content:post_edit': 'Posts / Edit post',
        'products:tier_list': 'Memberships',
        'products:membership_edit': 'Memberships / Edit membership',
        'products:product_list': 'Digital products',
        'products:product_edit': 'Digital products / Edit product',
        'chat:inbox': 'Inbox',
        'chat:inbox_thread': 'Inbox / Conversation',
        'accounts:buyer_settings': 'My library',
        'wallet:home': 'Wallet',
        'wallet:topup': 'Wallet / Funding request',
        'support': 'Support',
        'support_ticket': 'Support / Conversation',
        'accounts:start_creating': 'Start creating',
        'accounts:creator_signup': 'Start creating',
    }
    match = getattr(request, 'resolver_match', None)
    from apps.accounts.account_modes import creator_account, current_view

    creator = creator_account(request)
    view = current_view(request)
    email = buyer_email(request)
    from django.conf import settings

    operations = {}
    if (
        request.user.is_authenticated
        and request.user.is_staff
        and getattr(match, 'view_name', '') == 'admin:index'
    ):
        from apps.accounts.models import BankAccount, Creator
        from apps.common.models import SupportTicket

        if request.user.has_perm('accounts.view_creator'):
            operations.update(
                identity=Creator.objects.filter(
                    kyc_status='pending', closed_at__isnull=True
                ).count(),
                suspended=Creator.objects.filter(suspended_at__isnull=False).count(),
            )
        if request.user.has_perm('accounts.review_bankaccount') or request.user.has_perm(
            'accounts.view_bankaccount'
        ):
            operations['banks'] = BankAccount.objects.filter(review_status='pending').count()
        if request.user.has_perm('common.view_supportticket'):
            operations['support'] = SupportTicket.objects.filter(status='open').count()
    return {
        'verified_buyer_email': email,
        'google_signin_enabled': enabled() and not auth0_enabled(),
        'auth0_signin_enabled': auth0_enabled(),
        'wallet_enabled': settings.WALLET_ENABLED,
        'minimum_paid_price': settings.MIN_PAID_PRICE_PAISE // 100,
        'razorpay_test_checkout': settings.RAZORPAY_KEY_ID.startswith('rzp_test_'),
        'operations': operations,
        'account_view': view,
        'navigation_creator': creator,
        'can_use_creator_view': bool(creator),
        'can_start_creating': bool(email or request.user.is_authenticated)
        and not creator
        and not getattr(request.user, 'creator_profile', None),
        'account_email': email if view == 'member' and email else creator.email if creator else '',
        'dashboard_page_label': pages.get(
            getattr(match, 'view_name', ''),
            'Member view' if view == 'member' else 'Creator dashboard',
        ),
    }
