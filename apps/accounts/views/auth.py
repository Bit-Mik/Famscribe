from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.models import User
from django.contrib.auth.views import PasswordResetView
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from apps.accounts import services
from apps.accounts.authentication.policies import creator_eligible
from apps.accounts.models import Creator
from apps.common.security import normalize_email, rate_limit, safe_next


def creator_login_view(request):
    from apps.accounts.authentication.accounts import signin_view

    if request.method == 'POST':
        return signin_view(request)
    return redirect(
        reverse('accounts:buyer_signin')
        + ('?' + urlencode({'next': request.GET['next']}) if request.GET.get('next') else '')
    )


@require_POST
def creator_logout_view(request):
    from apps.accounts.authentication.auth0 import logout_url

    provider_logout = logout_url(request)
    logout(request)
    if provider_logout:
        return redirect(provider_logout)
    return redirect('accounts:creator_login')


@require_POST
def request_magic_link_view(request):
    from apps.common.http import request_data

    try:
        data = request_data(request)
        email = normalize_email(data.get('email', ''))
        if not rate_limit(
            'magic-ip', request.META.get('REMOTE_ADDR', ''), 20, 900
        ) or not rate_limit('magic-email', email, 5, 900):
            return JsonResponse(
                {'error': 'Please wait before requesting another link.'}, status=429
            )
        pending = User.objects.filter(
            email__iexact=email,
            is_active=False,
            creator_profile__signup_pending=True,
            creator_profile__closed_at__isnull=True,
        ).first()
        services.send_signin_link(
            email,
            safe_next(request, data.get('next', '/')),
            purpose='creator' if pending else 'buyer',
            user=pending,
        )
        return JsonResponse({'success': True, 'message': 'Check your email for a sign-in link.'})
    except ValidationError as error:
        return JsonResponse({'error': error.messages[0]}, status=400)
    except services.EmailDeliveryError as error:
        return JsonResponse({'error': str(error)}, status=503)


@require_GET
def verify_magic_link_view(request):
    row = services.consume_magic_link(request.GET.get('token', ''))
    if row is None:
        messages.error(request, 'This link is expired, invalid, or already used.')
        return redirect('accounts:buyer_signin')
    from apps.accounts.authentication import google as google_auth
    from apps.accounts.authentication.sessions import creator_session

    if row.purpose == 'creator_join':
        # Previously issued creator-signup links now prove a member account.
        # A publishing profile requires the separate setup form.
        pass
    elif row.purpose in {'creator', 'creator_signin'}:
        if not row.user or normalize_email(row.user.email) != row.email:
            messages.error(request, 'The account associated with this link has changed.')
            return redirect('accounts:creator_login')
        with transaction.atomic():
            creator = (
                Creator.objects.select_for_update()
                .filter(user=row.user, closed_at__isnull=True)
                .first()
            )
            if creator is None or row.user.is_staff or row.user.is_superuser:
                messages.error(request, 'This sign-in link is no longer valid.')
                return redirect('accounts:creator_login')
            if row.purpose == 'creator':
                if not creator.signup_pending or row.user.is_active:
                    messages.error(request, 'This activation link is no longer valid.')
                    return redirect('accounts:creator_login')
                creator.signup_pending = False
                creator.save(update_fields=['signup_pending'])
                row.user.is_active = True
                row.user.save(update_fields=['is_active'])
            elif not creator_eligible(row.user):
                messages.error(request, 'This creator account is unavailable.')
                return redirect('accounts:creator_login')
            try:
                google_auth.finish_pending_link(request, row.user, row.email)
            except (ValidationError, IntegrityError):
                messages.warning(
                    request,
                    'Your email is verified, but Google could not be connected. Use an email link to sign in.',
                )
        creator_session(request, row.user)
    elif row.purpose != 'buyer':
        messages.error(request, 'This link cannot be used for sign-in.')
        return redirect('accounts:creator_login')
    from apps.accounts.authentication.accounts import member_session

    member_session(request, row.email)
    default = reverse('accounts:buyer_settings')
    next_url = safe_next(request, request.GET.get('next'), default)
    from apps.accounts.account_modes import creator_account

    if not creator_account(request) and next_url == reverse('analytics:dashboard_root'):
        next_url = default
    return redirect(next_url)


@require_POST
def buyer_logout_view(request):
    from apps.accounts.authentication.auth0 import logout_url

    provider_logout = logout_url(request)
    logout(request)
    if provider_logout:
        return redirect(provider_logout)
    return redirect('home')


def buyer_signin_view(request):
    from apps.accounts.authentication.accounts import signin_view

    return signin_view(request)


def creator_signup_view(request):
    from apps.accounts.views.setup import setup_view

    return setup_view(request)


class ThrottledPasswordResetView(PasswordResetView):
    def post(self, request, *args, **kwargs):
        if not rate_limit('password-reset', request.META.get('REMOTE_ADDR', ''), 5, 900):
            return JsonResponse(
                {'error': 'Please wait before requesting another recovery email.'}, status=429
            )
        try:
            return super().post(request, *args, **kwargs)
        except Exception:
            form = self.get_form()
            form.add_error(None, 'Recovery email could not be sent. Please try again later.')
            return self.form_invalid(form)
