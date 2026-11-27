import hashlib
import time
from contextlib import contextmanager
from datetime import timedelta
from functools import wraps

from django.contrib.auth import SESSION_KEY
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import F
from django.http import HttpResponseForbidden
from django.shortcuts import redirect
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from apps.common.models import RateLimitCounter


def normalize_email(value):
    if not isinstance(value, str):
        raise ValidationError('Enter a valid email address.')
    value = value.strip().lower()
    validate_email(value)
    if len(value) > 254:
        raise ValidationError('Enter a valid email address.')
    return value


def buyer_email(request):
    """An email-only legacy session never establishes buyer identity."""
    # Django's lazy auth can flush a recovered session; resolve it before trusting identity data.
    if request.session.get(SESSION_KEY) and not request.user.is_authenticated:
        request._verified_buyer_email = None
        return None
    if not hasattr(request, '_verified_buyer_email'):
        from apps.accounts.models import BuyerIdentity

        identity = None
        identity_id = request.session.get('buyer_identity_id')
        if identity_id:
            try:
                identity = BuyerIdentity.objects.filter(
                    pk=identity_id, verified_at__isnull=False
                ).first()
            except (ValueError, ValidationError):
                pass
        request._verified_buyer_email = identity.email if identity else None
    return request._verified_buyer_email


def creator_required(view):
    @login_required(login_url='accounts:creator_login')
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        creator = getattr(request.user, 'creator_profile', None)
        if creator is None or not request.user.is_active:
            if (
                request.method in {'GET', 'HEAD'}
                and request.user.is_active
                and request.user.is_staff
            ):
                return redirect('admin:index')
            return HttpResponseForbidden('A creator account is required.')
        request.creator = creator
        if (
            creator.suspended_at
            and request.method == 'POST'
            and getattr(request.resolver_match, 'view_name', '')
            not in {
                'accounts:settings_dashboard',
                'accounts:kyc_mock_submit',
                'accounts:deactivate_creator',
            }
        ):
            return HttpResponseForbidden(
                'Publishing and payment actions are paused while your creator page is suspended.'
            )
        return view(request, *args, **kwargs)

    return wrapped


def owns_creator(request, creator_id):
    return (
        request.user.is_authenticated
        and request.user.is_active
        and (getattr(getattr(request.user, 'creator_profile', None), 'pk', None) == creator_id)
    )


def safe_next(request, value, default='/'):
    if isinstance(value, str) and url_has_allowed_host_and_scheme(
        value, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return value
    return default


def rate_limit(scope, subject, limit=10, seconds=900):
    bucket = int(time.time()) // seconds
    key = hashlib.sha256(f'{scope}:{subject}:{bucket}'.encode()).hexdigest()
    counter, _ = RateLimitCounter.objects.get_or_create(
        key=key, defaults={'expires_at': timezone.now() + timedelta(seconds=seconds)}
    )
    return bool(
        RateLimitCounter.objects.filter(pk=counter.pk, count__lt=limit).update(count=F('count') + 1)
    )


@contextmanager
def creator_write_lock(creator_id):
    """Acquire a write lock before balance reads, including on SQLite."""
    from apps.accounts.models import Creator

    with transaction.atomic():
        Creator.objects.filter(pk=creator_id).update(lock_version=F('lock_version') + 1)
        yield Creator.objects.select_for_update().get(pk=creator_id)
