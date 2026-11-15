import hashlib
import secrets
import time
from datetime import timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import BuyerIdentity, MagicLink
from apps.common.security import normalize_email


class EmailDeliveryError(Exception):
    pass


def generate_magic_link_token(email, purpose='buyer', user=None):
    email = normalize_email(email)
    token = secrets.token_urlsafe(32)
    MagicLink.objects.create(
        token_digest=hashlib.sha256(token.encode()).hexdigest(),
        email=email,
        purpose=purpose,
        user=user,
        expires_at=timezone.now() + timedelta(minutes=15),
    )
    return token


def consume_magic_link(token, max_age=900):
    if not isinstance(token, str) or len(token) > 256:
        return None
    now = timezone.now()
    row = MagicLink.objects.filter(
        token_digest=hashlib.sha256(token.encode()).hexdigest(),
        used_at__isnull=True,
        expires_at__gt=now,
        created_at__gte=now - timedelta(seconds=max_age),
    ).first()
    if row is None:
        return None
    with transaction.atomic():
        if not MagicLink.objects.filter(pk=row.pk, used_at__isnull=True, expires_at__gt=now).update(
            used_at=now
        ):
            return None
        return row


def send_signin_link(email, next_url='/', purpose='buyer', user=None):
    token = generate_magic_link_token(email, purpose=purpose, user=user)
    url = (
        settings.PUBLIC_BASE_URL
        + reverse('accounts:verify_magic_link')
        + '?'
        + urlencode({'token': token, 'next': next_url})
    )
    try:
        sent = send_mail(
            'Sign in to Famscribe',
            f'Open this link to verify your email and sign in:\n\n{url}\n\nIt expires in 15 minutes and works once.',
            settings.DEFAULT_FROM_EMAIL,
            [normalize_email(email)],
            fail_silently=False,
        )
        if sent != 1:
            raise EmailDeliveryError
    except Exception as error:
        MagicLink.objects.filter(token_digest=hashlib.sha256(token.encode()).hexdigest()).delete()
        raise EmailDeliveryError(
            'We could not send the email. Please try again shortly.'
        ) from error


def establish_buyer_session(request, email, authenticated_at=None):
    email = normalize_email(email)
    identity, _ = BuyerIdentity.objects.update_or_create(
        email=email, defaults={'verified_at': timezone.now()}
    )
    request.session.cycle_key()
    request.session.pop('buyer_email', None)
    request.session['buyer_identity_id'] = str(identity.pk)
    request.session['member_authenticated_at'] = (
        time.time() if authenticated_at is None else authenticated_at
    )
    request._verified_buyer_email = email
