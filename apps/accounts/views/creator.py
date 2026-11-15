from django.contrib import messages
from django.contrib.auth import logout
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_POST

from apps.accounts import services
from apps.accounts.forms import BankAccountForm, CreatorSettingsForm, KycSubmissionForm
from apps.accounts.page_addresses import page_address_prefix
from apps.common.security import creator_required


@creator_required
def settings_dashboard_view(request):
    form = CreatorSettingsForm(
        request.POST or None, request.FILES or None, instance=request.creator
    )
    if request.method == 'POST' and form.is_valid():
        try:
            form.save()
        except (ValidationError, IntegrityError):
            form.add_error(
                None,
                'These settings could not be saved. Check the profile address and uploaded images.',
            )
            return render(
                request, 'accounts/dashboard_settings.html', settings_context(form), status=400
            )
        messages.success(request, 'Settings updated.')
        return redirect('accounts:settings_dashboard')
    return render(request, 'accounts/dashboard_settings.html', settings_context(form))


def settings_context(form):
    return {
        'form': form,
        'page_address_prefix': page_address_prefix(),
        'message_prices': (0, 10, 20, 30, 50, 100, 200, 500, 1000),
    }


@creator_required
def kyc_onboarding_redirect_view(request):
    return render(
        request,
        'accounts/identity_verification.html',
        {'form': KycSubmissionForm(instance=request.creator)},
    )


@creator_required
@require_POST
def kyc_mock_submit_view(request):
    data = request.POST.copy()
    for old, new in [('id_type', 'kyc_id_type'), ('id_number', 'kyc_id_number')]:
        if old in data:
            data[new] = data[old]
    files = request.FILES.copy()
    if 'id_document' in files:
        files['kyc_id_document'] = files['id_document']
    form = KycSubmissionForm(data, files, instance=request.creator)
    if form.is_valid():
        services.submit_kyc(request.creator, form)
        messages.success(request, 'Documents submitted for manual identity review.')
        return redirect('analytics:payouts')
    return render(request, 'accounts/identity_verification.html', {'form': form}, status=400)


@creator_required
@require_POST
def add_bank_account_view(request):
    form = BankAccountForm(request.POST)
    if form.is_valid():
        try:
            bank = services.save_bank_account(request.creator, form.cleaned_data)
            messages.success(
                request,
                'Bank details saved. They are awaiting our review.'
                if bank.review_status == bank.ReviewStatus.PENDING
                else 'These bank details are already saved.',
            )
            return redirect('analytics:payouts')
        except ValidationError as error:
            form.add_error(None, error)
    from apps.analytics.views import payouts_context

    return render(
        request,
        'analytics/dashboard_payouts.html',
        {**payouts_context(request), 'bank_form': form, 'open_bank_modal': True},
        status=400,
    )


@require_GET
def check_slug_view(request):
    from django.utils.text import slugify

    from apps.accounts.page_addresses import is_slug_available

    slug = slugify(request.GET.get('slug', '').strip())
    creator = (
        getattr(request.user, 'creator_profile', None) if request.user.is_authenticated else None
    )
    result = (
        {'available': True, 'reason': 'This is your current page address.'}
        if creator and creator.slug == slug
        else is_slug_available(slug)
    )
    return JsonResponse({**result, 'slug': slug})


@creator_required
@require_POST
def deactivate_creator_view(request):
    import time

    if request.user.has_usable_password():
        confirmed = request.user.check_password(request.POST.get('password', ''))
    else:
        confirmed = (
            request.session.get('creator_authenticated_user') == request.user.pk
            and 0 <= time.time() - request.session.get('creator_authenticated_at', 0) <= 600
            and request.POST.get('confirm_email', '').strip().lower() == request.user.email.lower()
        )
    if not confirmed:
        messages.error(
            request,
            'Enter your current password to close your account.'
            if request.user.has_usable_password()
            else 'Sign in again with Google or an email link, then confirm your email to close your account within 10 minutes.',
        )
        return redirect('accounts:settings_dashboard')
    services.deactivate_creator(request.creator)
    logout(request)
    messages.success(
        request, 'Your creator account is closed. Purchase and financial records are retained.'
    )
    return redirect('home')
