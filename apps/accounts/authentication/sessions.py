"""Django session establishment shared by all public sign-in methods."""

import time

from django.contrib.auth import login


def creator_session(request, user, authenticated_at=None):
    if authenticated_at is None:
        request.session.pop('auth0_authenticated_issuer', None)
    login(request, user, backend='django.contrib.auth.backends.ModelBackend')
    from apps.common.security import buyer_email

    existing_email = buyer_email(request)
    if existing_email and existing_email != user.email.strip().lower():
        request.session.pop('buyer_identity_id', None)
        request.session.pop('member_authenticated_at', None)
        request._verified_buyer_email = None
    request.session['creator_authenticated_at'] = (
        time.time() if authenticated_at is None else authenticated_at
    )
    request.session['creator_authenticated_user'] = user.pk
    request.session['account_view'] = 'member'
