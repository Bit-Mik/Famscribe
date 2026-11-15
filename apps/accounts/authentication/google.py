"""Bounded Google OpenID flow. Provider tokens are verified and discarded."""

import base64
import hashlib
import secrets
import time
from urllib.parse import urlencode

import requests
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from google.oauth2 import id_token

from apps.accounts.models import GoogleIdentity
from apps.common.security import normalize_email

CERTS_URL = 'https://www.googleapis.com/oauth2/v1/certs'


def enabled():
    return bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET)


def authorization_url(request, callback, intent, next_url):
    state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
    request.session.pop('pending_google', None)
    request.session['google_oauth'] = {
        'state': state,
        'nonce': nonce,
        'verifier': verifier,
        'created': time.time(),
        'intent': intent,
        'next': next_url,
        'callback': callback,
    }
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
    )
    return 'https://accounts.google.com/o/oauth2/v2/auth?' + urlencode(
        {
            'client_id': settings.GOOGLE_CLIENT_ID,
            'redirect_uri': callback,
            'response_type': 'code',
            'scope': 'openid email profile',
            'state': state,
            'nonce': nonce,
            'code_challenge': challenge,
            'code_challenge_method': 'S256',
            'prompt': 'select_account',
        }
    )


class CertificateResponse:
    def __init__(self, response):
        self.status = response.status_code
        self.data = response.content


def certificate_request(url, method='GET', **kwargs):
    if url != CERTS_URL or method != 'GET':
        raise ValueError('Unexpected certificate endpoint.')
    response = requests.request('GET', url, timeout=10, allow_redirects=False)
    if len(response.content) > 100_000:
        raise ValueError('Certificate response is too large.')
    return CertificateResponse(response)


def exchange_code(code, flow):
    if not isinstance(code, str) or not code or len(code) > 4096:
        raise ValueError('Invalid authorization code.')
    response = requests.request(
        'POST',
        'https://oauth2.googleapis.com/token',
        timeout=10,
        allow_redirects=False,
        data={
            'code': code,
            'client_id': settings.GOOGLE_CLIENT_ID,
            'client_secret': settings.GOOGLE_CLIENT_SECRET,
            'redirect_uri': flow['callback'],
            'grant_type': 'authorization_code',
            'code_verifier': flow['verifier'],
        },
    )
    if response.status_code != 200 or len(response.content) > 100_000:
        raise ValueError('Token exchange failed.')
    token = response.json().get('id_token')
    if not isinstance(token, str) or len(token) > 20_000:
        raise ValueError('Missing ID token.')
    claims = id_token.verify_oauth2_token(
        token, certificate_request, audience=settings.GOOGLE_CLIENT_ID
    )
    # Library checks signature/expiry/issuer; explicitly constrain all account claims too.
    if (
        claims.get('iss') not in {'accounts.google.com', 'https://accounts.google.com'}
        or claims.get('aud') != settings.GOOGLE_CLIENT_ID
        or claims.get('azp', settings.GOOGLE_CLIENT_ID) != settings.GOOGLE_CLIENT_ID
        or claims.get('email_verified') is not True
        or claims.get('nonce') != flow['nonce']
        or not isinstance(claims.get('exp'), (int, float))
        or claims['exp'] <= time.time()
        or not isinstance(claims.get('sub'), str)
        or not 1 <= len(claims['sub']) <= 255
    ):
        raise ValueError('Invalid account claims.')
    email = normalize_email(claims.get('email'))
    # Google can prove current ownership of Gmail/Workspace addresses. A
    # third-party address may only have been verified at account creation.
    authoritative = email.endswith('@gmail.com') or (
        isinstance(claims.get('hd'), str) and bool(claims['hd'])
    )
    return {'subject': claims['sub'], 'email': email, 'email_authoritative': authoritative}


@transaction.atomic
def link_identity(user, subject):
    from apps.accounts.authentication.policies import member_eligible

    if not member_eligible(user):
        raise ValidationError('This account cannot use this sign-in method.')
    identity, _ = GoogleIdentity.objects.get_or_create(subject=subject, defaults={'user': user})
    if identity.user_id != user.pk:
        raise ValidationError('This Google account is already connected to another account.')
    return identity


def finish_pending_link(request, user, email):
    pending = request.session.pop('pending_google', None)
    if (
        pending
        and pending.get('email') == email
        and pending.get('user_id') in (None, user.pk)
        and 0 <= time.time() - pending.get('created', 0) <= 900
    ):
        link_identity(user, pending['subject'])
