"""Auth0 authorization-code login; provider tokens never enter the session."""

import base64
import hashlib
import re
import secrets
import time
from urllib.parse import urlencode

import jwt
import requests
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.views.decorators.debug import sensitive_variables

from apps.accounts.models import Auth0Identity
from apps.common.security import normalize_email


def enabled():
    return bool(settings.AUTH0_DOMAIN and settings.AUTH0_CLIENT_ID and settings.AUTH0_CLIENT_SECRET)


def issuer():
    # Only deployment configuration determines the host, never request/token data.
    domain = settings.AUTH0_DOMAIN
    if len(domain) > 247 or not re.fullmatch(
        r'[a-zA-Z0-9](?:[a-zA-Z0-9-]*[a-zA-Z0-9])?(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]*[a-zA-Z0-9])?)+',
        domain,
    ):
        raise ValueError('Configure an Auth0 domain without a scheme, port or path.')
    return 'https://' + domain.lower() + '/'


def authorization_url(request, callback, next_url, google=False):
    state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
    base = issuer()
    request.session.pop('pending_auth0', None)
    request.session.pop('pending_google', None)
    request.session['auth0_oauth'] = {
        'state': state,
        'nonce': nonce,
        'verifier': verifier,
        'created': time.time(),
        'next': next_url,
        'callback': callback,
        'issuer': base,
    }
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
    )
    params = {
        'client_id': settings.AUTH0_CLIENT_ID,
        'redirect_uri': callback,
        'response_type': 'code',
        'scope': 'openid email profile',
        'state': state,
        'nonce': nonce,
        'prompt': 'login',
        'code_challenge': challenge,
        'code_challenge_method': 'S256',
    }
    if google:
        params['connection'] = 'google-oauth2'
    return base + 'authorize?' + urlencode(params)


@sensitive_variables()
def exchange_code(code, flow):
    if not isinstance(code, str) or not 1 <= len(code) <= 4096 or flow['issuer'] != issuer():
        raise ValueError('Invalid authorization code or tenant.')
    response = requests.request(
        'POST',
        issuer() + 'oauth/token',
        timeout=10,
        allow_redirects=False,
        data={
            'code': code,
            'client_id': settings.AUTH0_CLIENT_ID,
            'client_secret': settings.AUTH0_CLIENT_SECRET,
            'redirect_uri': flow['callback'],
            'grant_type': 'authorization_code',
            'code_verifier': flow['verifier'],
        },
    )
    if response.status_code != 200 or len(response.content) > 100_000:
        raise ValueError('Token exchange failed.')
    token_data = response.json()
    if not isinstance(token_data, dict):
        raise ValueError('Invalid token response.')
    token = token_data.get('id_token')
    if not isinstance(token, str) or not 1 <= len(token) <= 20_000:
        raise ValueError('Missing ID token.')
    header = jwt.get_unverified_header(token)
    if (
        header.get('alg') != 'RS256'
        or not isinstance(header.get('kid'), str)
        or len(header['kid']) > 255
    ):
        raise ValueError('Unsupported signing key.')
    response = requests.request(
        'GET', issuer() + '.well-known/jwks.json', timeout=10, allow_redirects=False
    )
    if response.status_code != 200 or len(response.content) > 100_000:
        raise ValueError('Signing keys unavailable.')
    key_data = response.json()
    if not isinstance(key_data, dict):
        raise ValueError('Invalid signing key response.')
    keys = key_data.get('keys')
    if not isinstance(keys, list) or len(keys) > 20:
        raise ValueError('Invalid signing keys.')
    matches = [
        key
        for key in keys
        if isinstance(key, dict)
        and key.get('kid') == header['kid']
        and key.get('kty') == 'RSA'
        and key.get('use', 'sig') == 'sig'
        and key.get('alg', 'RS256') == 'RS256'
    ]
    if len(matches) != 1:
        raise ValueError('Unknown signing key.')
    key = jwt.PyJWK.from_dict(matches[0], algorithm='RS256').key
    claims = jwt.decode(
        token,
        key,
        algorithms=['RS256'],
        audience=settings.AUTH0_CLIENT_ID,
        issuer=issuer(),
        options={
            'require': ['exp', 'iat', 'iss', 'aud', 'sub', 'nonce', 'email', 'email_verified']
        },
    )
    if (
        claims['email_verified'] is not True
        or claims['nonce'] != flow['nonce']
        or claims.get('azp', settings.AUTH0_CLIENT_ID) != settings.AUTH0_CLIENT_ID
        or isinstance(claims['exp'], bool)
        or not isinstance(claims['exp'], (int, float))
        or isinstance(claims['iat'], bool)
        or not isinstance(claims['iat'], (int, float))
        or not isinstance(claims['sub'], str)
        or not 1 <= len(claims['sub']) <= 255
    ):
        raise ValueError('Invalid account claims.')
    # A multi-audience ID token must explicitly identify this authorized party.
    if (
        isinstance(claims['aud'], list)
        and len(claims['aud']) > 1
        and claims.get('azp') != settings.AUTH0_CLIENT_ID
    ):
        raise ValueError('Invalid authorized party.')
    return {'issuer': issuer(), 'subject': claims['sub'], 'email': normalize_email(claims['email'])}


@transaction.atomic
def link_identity(user, tenant, subject):
    from apps.accounts.authentication.policies import member_eligible

    if tenant != issuer() or not member_eligible(user):
        raise ValidationError('This account cannot use this sign-in method.')
    identity, _ = Auth0Identity.objects.get_or_create(
        issuer=tenant, subject=subject, defaults={'user': user}
    )
    if identity.user_id != user.pk:
        raise ValidationError('This sign-in is already connected to another account.')
    return identity


def finish_pending_link(request, user, email):
    pending = request.session.pop('pending_auth0', None)
    if (
        enabled()
        and pending
        and pending.get('email') == email
        and pending.get('user_id') in (None, user.pk)
        and pending.get('issuer') == issuer()
        and 0 <= time.time() - pending.get('created', 0) <= 900
    ):
        link_identity(user, pending['issuer'], pending['subject'])
        return pending['issuer']


def logout_url(request):
    if enabled() and request.session.get('auth0_authenticated_issuer') == issuer():
        return (
            issuer()
            + 'v2/logout?'
            + urlencode(
                {
                    'client_id': settings.AUTH0_CLIENT_ID,
                    'returnTo': settings.PUBLIC_BASE_URL.rstrip('/') + '/',
                }
            )
        )
    return None
