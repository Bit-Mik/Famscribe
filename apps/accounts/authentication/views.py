import json
import secrets
import time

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
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_GET, require_POST
from google.auth.exceptions import GoogleAuthError

from apps.accounts.authentication import google as google_auth
from apps.accounts.authentication.passwords import password_rules
from apps.accounts.models import BuyerIdentity, GoogleIdentity
from apps.common.security import normalize_email, rate_limit, safe_next


@never_cache
@sensitive_post_parameters('password')
@sensitive_variables('data')
@require_POST
def password_check_view(request):
    if not rate_limit('password-check', request.META.get('REMOTE_ADDR', ''), 120, 60):
        return JsonResponse({'error': 'Please wait a moment before checking again.'}, status=429)
    if len(request.body) > 8192:
        return JsonResponse({'error': 'Input too long.'}, status=400)
    try:
        data = json.loads(request.body)
        if not isinstance(data, dict):
            raise ValueError
        for key, limit in [('password', 1024), ('username', 150), ('email', 254)]:
            if not isinstance(data.get(key, ''), str) or len(data.get(key, '')) > limit:
                raise ValueError
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({'error': 'Invalid input.'}, status=400)
    return JsonResponse(
        {
            'rules': [
                {'id': rule['id'], 'satisfied': rule['satisfied']}
                for rule in password_rules(
                    data.get('password', ''), data.get('username', ''), data.get('email', '')
                )
            ]
        }
    )


@never_cache
def creator_email_view(request, signup=False):
    from urllib.parse import urlencode

    from apps.accounts.authentication.accounts import signin_view

    if request.method == 'POST':
        return signin_view(request)
    next_url = request.GET.get('next') or (
        reverse('accounts:creator_signup') if signup else reverse('accounts:buyer_settings')
    )
    return redirect(reverse('accounts:buyer_signin') + '?' + urlencode({'next': next_url}))


@never_cache
@require_POST
def google_start_view(request):
    if not google_auth.enabled():
        messages.error(request, 'Google sign-in is not available yet. Use email or your password.')
        return redirect('accounts:creator_login')
    if not rate_limit('google-start', request.META.get('REMOTE_ADDR', ''), 20, 900):
        return JsonResponse({'error': 'Please wait before trying again.'}, status=429)
    intent = 'buyer'
    default = reverse('accounts:buyer_settings')
    callback = settings.PUBLIC_BASE_URL.rstrip('/') + reverse('accounts:google_callback')
    return redirect(
        google_auth.authorization_url(
            request, callback, intent, safe_next(request, request.POST.get('next'), default)
        )
    )


@never_cache
@sensitive_variables('flow', 'claims')
@require_GET
def google_callback_view(request):
    flow = request.session.pop('google_oauth', None)
    try:
        if (
            not google_auth.enabled()
            or not flow
            or not 0 <= time.time() - flow.get('created', 0) <= 600
            or not secrets.compare_digest(request.GET.get('state', ''), flow['state'])
            or request.GET.get('error')
        ):
            raise ValueError('Invalid or expired sign-in request.')
        claims = google_auth.exchange_code(request.GET.get('code'), flow)
        email = claims['email']
        from apps.accounts.authentication.accounts import (
            member_account,
            member_eligible,
            member_session,
        )

        with transaction.atomic():
            identity = (
                GoogleIdentity.objects.select_related('user')
                .filter(subject=claims['subject'])
                .first()
            )
            if identity:
                user = identity.user
                if not member_eligible(user):
                    raise ValidationError('This account is unavailable.')
                # Stable provider identity belongs to the original account;
                # changing a provider email must not reassign wallet/purchases.
                email = normalize_email(user.email)
            else:
                users = list(User.objects.filter(email__iexact=email)[:2])
                if users and (len(users) != 1 or not member_eligible(users[0])):
                    raise ValidationError('Use your original sign-in method for this account.')
                from apps.payments.models import Transaction

                retained = (
                    BuyerIdentity.objects.filter(email=email).exists()
                    or Transaction.objects.filter(buyer_email=email).exists()
                )
                if claims.get('email_authoritative') is not True and (users or retained):
                    # Don't merge retained purchases on a third-party address
                    # that Google cannot prove is still owned by this person.
                    request.session['pending_google'] = {
                        **claims,
                        'user_id': users[0].pk if users else None,
                        'created': time.time(),
                        'next': flow['next'],
                    }
                    messages.info(
                        request,
                        'Confirm your original Famscribe account once to connect Google.',
                    )
                    from urllib.parse import urlencode

                    return redirect(
                        reverse('accounts:confirm_account')
                        + '?'
                        + urlencode({'next': flow['next']})
                    )
                user = member_account(email)
                if not user:
                    raise ValidationError('This account is unavailable.')
                google_auth.link_identity(user, claims['subject'])
        member_session(request, email, user=user)
        return redirect(safe_next(request, flow['next'], '/'))
    except (
        ValueError,
        ValidationError,
        IntegrityError,
        requests.RequestException,
        GoogleAuthError,
        KeyError,
        TypeError,
    ):
        messages.error(
            request, 'Google sign-in could not be completed. Try again or use an email link.'
        )
        return redirect('accounts:creator_login')
