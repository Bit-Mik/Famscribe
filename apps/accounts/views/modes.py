from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.accounts.account_modes import creator_account, member_email_for_creator, signed_in_creator
from apps.accounts.authentication.sessions import creator_session
from apps.accounts.services import establish_buyer_session
from apps.common.security import buyer_email


@never_cache
@require_POST
def switch_account_view(request):
    target = request.POST.get('view')
    if target not in {'creator', 'member'}:
        return HttpResponseBadRequest('Choose creator or member view.')
    if target == 'creator':
        user = creator_account(request)
        if user is None:
            return HttpResponseForbidden(
                'A creator account is required. You can start creating from the member menu.'
            )
        if not request.user.is_authenticated:
            # A view switch is not a fresh authentication for sensitive account actions.
            creator_session(
                request, user, authenticated_at=request.session.get('member_authenticated_at', 0)
            )
        request.session['account_view'] = 'creator'
        return redirect('analytics:dashboard_root')

    if not buyer_email(request) and (user := signed_in_creator(request)):
        if email := member_email_for_creator(user):
            establish_buyer_session(
                request, email, authenticated_at=request.session.get('creator_authenticated_at', 0)
            )
    request.session['account_view'] = 'member'
    return redirect('home')
