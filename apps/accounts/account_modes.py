"""Account navigation preferences; purchases and creator permissions stay independent."""

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError

from apps.common.security import buyer_email, normalize_email

CREATOR_PAGES = {
    'analytics:dashboard_root',
    'analytics:earnings',
    'analytics:payouts',
    'analytics:audience',
    'analytics:analytics',
    'accounts:settings_dashboard',
    'accounts:kyc_onboarding',
    'accounts:kyc_mock_submit',
    'accounts:add_bank_account',
    'content:post_list',
    'content:post_edit',
    'products:tier_list',
    'products:membership_edit',
    'products:product_list',
    'products:product_edit',
    'chat:inbox',
    'chat:inbox_thread',
}


def signed_in_creator(request):
    user = request.user
    creator = (
        getattr(user, 'creator_profile', None) if user.is_authenticated and user.is_active else None
    )
    return user if creator and not creator.closed_at and not creator.signup_pending else None


def creator_account(request):
    if hasattr(request, '_navigation_creator'):
        return request._navigation_creator
    user = signed_in_creator(request)
    if user is None and (email := buyer_email(request)):
        # Email proof can open only one eligible, nonstaff creator account.
        from apps.accounts.authentication.policies import creator_eligible

        candidates = list(
            User.objects.filter(email__iexact=email).select_related('creator_profile')[:2]
        )
        user = candidates[0] if len(candidates) == 1 and creator_eligible(candidates[0]) else None
    request._navigation_creator = user
    return user


def current_view(request):
    page = getattr(getattr(request, 'resolver_match', None), 'view_name', '')
    if page in CREATOR_PAGES:
        return 'creator'
    if page == 'accounts:buyer_settings':
        return 'member'
    preferred = request.session.get('account_view')
    if preferred == 'creator' and creator_account(request):
        return 'creator'
    return 'member'


def member_email_for_creator(user):
    """Use the authenticated account's managed email only if it is unambiguous."""
    try:
        email = normalize_email(user.email)
    except ValidationError:
        return None
    return email if User.objects.filter(email__iexact=email).count() == 1 else None
