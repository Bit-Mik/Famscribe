"""One public account flow. Publishing is an explicit, separate setup step."""

import hashlib
import secrets
import time
from datetime import timedelta
from urllib.parse import urlencode

from django import forms
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import F
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters

from apps.accounts import services
from apps.accounts.authentication.policies import member_eligible
from apps.common.security import normalize_email, rate_limit, safe_next


def lock_member_email(email):
    """Caller holds a transaction; share the registration lock with provider linking."""
    from apps.common.models import RateLimitCounter

    email = normalize_email(email)
    key = hashlib.sha256(('signup:' + email).encode()).hexdigest()
    lock, _ = RateLimitCounter.objects.get_or_create(
        key=key, defaults={'expires_at': timezone.now() + timedelta(days=1)}
    )
    RateLimitCounter.objects.filter(pk=lock.pk).update(count=F('count') + 1)


@transaction.atomic
def member_account(email):
    """Called only after proof; serialize with existing registration per email."""
    email = normalize_email(email)
    lock_member_email(email)
    users = list(User.objects.filter(email__iexact=email).select_related('creator_profile')[:2])
    if users:
        return users[0] if len(users) == 1 and member_eligible(users[0]) else None
    user = User(username='member-' + secrets.token_hex(16), email=email)
    user.set_unusable_password()
    user.save()
    return user


def member_session(request, email, user=None):
    from apps.accounts.authentication.auth0 import finish_pending_link as finish_auth0_link
    from apps.accounts.authentication.google import finish_pending_link
    from apps.accounts.authentication.sessions import creator_session

    user = user or member_account(email)
    if user and member_eligible(user):
        auth0_tenant = None
        try:
            finish_pending_link(request, user, email)
            auth0_tenant = finish_auth0_link(request, user, email)
        except (ValidationError, IntegrityError):
            messages.warning(
                request,
                'You are signed in, but the additional sign-in method could not be connected. Try connecting it again.',
            )
        creator_session(request, user)
        if auth0_tenant:
            request.session['auth0_authenticated_issuer'] = auth0_tenant
    else:
        # Email proof grants consumer access only for ambiguous/closed/staff
        # addresses; it must never retain a different account's login.
        logout(request)
    services.establish_buyer_session(request, email)
    request.session['account_view'] = 'member'
    return user


class EmailSignInForm(forms.Form):
    email = forms.EmailField(
        max_length=254, widget=forms.EmailInput(attrs={'autocomplete': 'email'})
    )
    next = forms.CharField(required=False, widget=forms.HiddenInput)


class AccountPasswordForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault('label_suffix', '')
        super().__init__(*args, **kwargs)
        self.fields['username'].label = 'Email or username'

    def clean(self):
        identifier = self.cleaned_data.get('username', '')
        if '@' in identifier:
            users = list(User.objects.filter(email__iexact=identifier.strip())[:2])
            self.cleaned_data['username'] = (
                users[0].username if len(users) == 1 else 'invalid-' + secrets.token_hex(16)
            )
        return super().clean()

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not member_eligible(user):
            raise forms.ValidationError('Please check your sign-in details.', code='invalid_login')


@never_cache
@sensitive_post_parameters('password')
def signin_view(request):
    # Older clients may still submit account confirmation to this endpoint.
    pending = _pending_account_link(request) if request.method == 'POST' else None
    return _signin_view(request, pending=pending)


@never_cache
@sensitive_post_parameters('password')
def confirm_account_view(request):
    pending = _pending_account_link(request)
    if not pending:
        messages.info(request, 'Start sign-in again to connect your account.')
        return redirect('accounts:buyer_signin')
    return _signin_view(request, pending=pending)


def _pending_account_link(request):
    """Only a recent provider callback may open the original-account confirmation."""
    for key in ('pending_auth0', 'pending_google'):
        pending = request.session.get(key)
        if pending is None:
            continue
        created = pending.get('created') if isinstance(pending, dict) else None
        if isinstance(created, (int, float)) and 0 <= time.time() - created <= 900:
            return pending
        request.session.pop(key, None)
    return None


def _signin_view(request, pending=None):
    """Preserve local proof for account linking and provider-free development."""
    default = reverse('accounts:buyer_settings')
    next_url = safe_next(
        request,
        request.POST.get('next') or request.GET.get('next') or (pending or {}).get('next'),
        default,
    )
    form_action = reverse('accounts:confirm_account' if pending else 'accounts:buyer_signin')
    password_attempt = request.method == 'POST' and 'password' in request.POST
    email_form = EmailSignInForm(
        request.POST if request.method == 'POST' and not password_attempt else None,
        initial={'next': next_url},
        prefix=None,
    )
    password_form = AccountPasswordForm(request, data=request.POST if password_attempt else None)
    if request.method == 'POST':
        if password_attempt:
            if not rate_limit('creator-login', request.META.get('REMOTE_ADDR', ''), 15, 900):
                password_form.add_error(None, 'Too many attempts. Try again later.')
            elif password_form.is_valid():
                from apps.accounts.account_modes import member_email_for_creator
                from apps.accounts.authentication.sessions import creator_session

                user = password_form.get_user()
                if email := member_email_for_creator(user):
                    member_session(request, email, user=user)
                else:
                    creator_session(request, user)
                return redirect(next_url)
        elif email_form.is_valid():
            email = normalize_email(email_form.cleaned_data['email'])
            if not rate_limit(
                'signin', request.META.get('REMOTE_ADDR', ''), 10, 900
            ) or not rate_limit('magic-email', email, 5, 900):
                email_form.add_error(None, 'Please wait before requesting another link.')
            else:
                pending_creator = User.objects.filter(
                    email__iexact=email,
                    is_active=False,
                    creator_profile__signup_pending=True,
                    creator_profile__closed_at__isnull=True,
                ).first()
                try:
                    services.send_signin_link(
                        email,
                        next_url,
                        purpose='creator' if pending_creator else 'buyer',
                        user=pending_creator,
                    )
                except services.EmailDeliveryError as error:
                    email_form.add_error(None, str(error))
                else:
                    messages.success(request, 'Check your email for the sign-in link.')
                    return redirect(
                        form_action + ('?' + urlencode({'next': next_url}) if pending else '')
                    )
    return render(
        request,
        'accounts/confirm_account.html' if pending else 'accounts/signin.html',
        {
            'email_form': email_form,
            'password_form': password_form,
            'password_attempt': password_attempt,
            'email_attempt': request.method == 'POST' and not password_attempt,
            'auth_intent': 'buyer',
            'auth_next': next_url,
            'form_action': form_action,
        },
    )
