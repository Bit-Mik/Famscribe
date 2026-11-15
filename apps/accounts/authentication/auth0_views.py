import secrets
import time
from urllib.parse import urlencode

import jwt
import requests
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_variables
from django.views.decorators.http import require_GET, require_POST

from apps.accounts.authentication import auth0 as auth0_auth
from apps.accounts.models import Auth0Identity, BuyerIdentity
from apps.common.security import normalize_email, rate_limit, safe_next


@never_cache
@require_POST
def start_view(request):
    if not auth0_auth.enabled():
        messages.error(
            request, 'This sign-in option is not available yet. Use your existing password.'
        )
        return redirect('accounts:buyer_signin')
    if not rate_limit('auth0-start', request.META.get('REMOTE_ADDR', ''), 20, 900):
        return JsonResponse({'error': 'Please wait before trying again.'}, status=429)
    callback = settings.PUBLIC_BASE_URL.rstrip('/') + reverse('accounts:auth0_callback')
    try:
        return redirect(
            auth0_auth.authorization_url(
                request,
                callback,
                safe_next(request, request.POST.get('next'), reverse('accounts:buyer_settings')),
                google=request.POST.get('connection') == 'google',
            )
        )
    except ValueError:
        messages.error(
            request, 'This sign-in option is not available yet. Use your existing password.'
        )
        return redirect('accounts:buyer_signin')


@never_cache
@sensitive_variables()
@require_GET
def callback_view(request):
    flow = request.session.pop('auth0_oauth', None)
    try:
        if (
            not auth0_auth.enabled()
            or not flow
            or not 0 <= time.time() - flow.get('created', 0) <= 600
            or not secrets.compare_digest(request.GET.get('state', ''), flow['state'])
            or request.GET.get('error')
        ):
            raise ValueError('Invalid or expired sign-in request.')
        claims = auth0_auth.exchange_code(request.GET.get('code'), flow)
        from apps.accounts.authentication.accounts import (
            lock_member_email,
            member_account,
            member_eligible,
            member_session,
        )

        with transaction.atomic():
            identity = (
                Auth0Identity.objects.select_related('user')
                .filter(issuer=claims['issuer'], subject=claims['subject'])
                .first()
            )
            if identity:
                user = identity.user
                if not member_eligible(user):
                    raise ValidationError('This account is unavailable.')
                email = normalize_email(user.email)
            else:
                email = claims['email']
                lock_member_email(email)
                users = list(User.objects.filter(email__iexact=email)[:2])
                if users and (len(users) != 1 or not member_eligible(users[0])):
                    raise ValidationError('Use your original sign-in method for this account.')
                from apps.payments.models import Transaction

                retained = (
                    BuyerIdentity.objects.filter(email=email).exists()
                    or Transaction.objects.filter(buyer_email=email).exists()
                )
                if users or retained:
                    request.session['pending_auth0'] = {
                        **claims,
                        'user_id': users[0].pk if users else None,
                        'created': time.time(),
                        'next': flow['next'],
                    }
                    messages.info(
                        request,
                        'Confirm your original Famscribe account once to connect your new sign-in method.',
                    )
                    return redirect(
                        reverse('accounts:confirm_account')
                        + '?'
                        + urlencode({'next': flow['next']})
                    )
                user = member_account(email)
                if not user:
                    raise ValidationError('This account is unavailable.')
                auth0_auth.link_identity(user, claims['issuer'], claims['subject'])
        member_session(request, email, user=user)
        request.session['auth0_authenticated_issuer'] = claims['issuer']
        return redirect(safe_next(request, flow['next'], '/'))
    except (
        ValueError,
        ValidationError,
        IntegrityError,
        requests.RequestException,
        jwt.PyJWTError,
        KeyError,
        TypeError,
    ):
        messages.error(
            request,
            'Sign-in could not be completed. Check that your email is verified and try again.',
        )
        return redirect('accounts:buyer_signin')
