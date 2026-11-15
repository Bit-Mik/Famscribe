from urllib.parse import urlencode

from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.text import slugify
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from apps.accounts.account_modes import creator_account
from apps.accounts.authentication.accounts import member_account
from apps.accounts.authentication.sessions import creator_session
from apps.accounts.models import Creator
from apps.accounts.page_addresses import (
    is_slug_available,
    page_address_prefix,
    suggest_page_address,
)
from apps.common.security import buyer_email, rate_limit


class CreatorSetupForm(forms.Form):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault('label_suffix', '')
        super().__init__(*args, **kwargs)
        self.automatic_address = (
            not self.is_bound
            or not self.data.get('page_address')
            or self.data.get('page_address_mode') == 'automatic'
        )
        if not self.is_bound:
            self.initial.setdefault(
                'page_address', suggest_page_address(self.initial.get('name', ''))
            )
        self.fields['page_address_mode'].initial = (
            'automatic' if self.automatic_address else 'manual'
        )

    name = forms.CharField(
        label='Your name', max_length=150, widget=forms.TextInput(attrs={'autocomplete': 'name'})
    )
    page_address = forms.SlugField(
        label='Your page address',
        max_length=50,
        required=False,
        help_text='We choose an address for you. Edit it here or change it later in creator settings.',
    )
    page_address_mode = forms.ChoiceField(
        choices=[('automatic', 'Automatic'), ('manual', 'Manual')],
        required=False,
        widget=forms.HiddenInput,
    )
    bio = forms.CharField(
        label='About your work',
        max_length=2000,
        widget=forms.Textarea(attrs={'rows': 4}),
        help_text='Tell people what you create and what they can expect from you.',
    )
    publish_as_creator = forms.BooleanField(label='I want to publish content on Famscribe')

    def clean_page_address(self):
        address = slugify(self.cleaned_data['page_address'])
        if not address:
            return suggest_page_address(self.cleaned_data.get('name', ''))
        result = is_slug_available(address)
        if not result['available']:
            if self.automatic_address:
                return suggest_page_address(self.cleaned_data.get('name', ''))
            raise forms.ValidationError(result['reason'])
        return address


@never_cache
@require_GET
def page_address_suggestion_view(request):
    email = buyer_email(request)
    if not email:
        return JsonResponse({'error': 'Sign in to create your page.'}, status=401)
    if not rate_limit('page-address-suggestion', email, 60, 60):
        return JsonResponse({'error': 'Please wait before trying again.'}, status=429)
    name = request.GET.get('name', '')
    if len(name) > 150:
        return JsonResponse({'error': 'Your name must be 150 characters or fewer.'}, status=400)
    try:
        return JsonResponse({'address': suggest_page_address(name)})
    except ValidationError as error:
        return JsonResponse({'error': error.messages[0]}, status=400)


def _create_creator(user, form):
    address = form.cleaned_data['page_address']
    for attempt in range(3):
        try:
            with transaction.atomic():
                return Creator.objects.create(user=user, slug=address, bio=form.cleaned_data['bio'])
        except IntegrityError:
            if (
                not form.automatic_address
                or attempt == 2
                or not Creator.objects.filter(slug=address).exists()
            ):
                raise
            address = suggest_page_address(form.cleaned_data['name'])


@never_cache
def setup_view(request):
    email = buyer_email(request)
    if user := creator_account(request):
        if not request.user.is_authenticated:
            creator_session(
                request, user, authenticated_at=request.session.get('member_authenticated_at', 0)
            )
        request.session['account_view'] = 'creator'
        return redirect('analytics:dashboard_root')
    if not email:
        return redirect(
            reverse('accounts:buyer_signin')
            + '?'
            + urlencode({'next': reverse('accounts:start_creating')})
        )
    form = CreatorSetupForm(
        request.POST or None,
        initial={'name': request.user.get_full_name() if request.user.is_authenticated else ''},
    )
    if request.method == 'POST' and form.is_valid():
        if not rate_limit('creator-setup', email, 5, 900):
            form.add_error(None, 'Please wait before trying again.')
        else:
            try:
                with transaction.atomic():
                    user = member_account(email)
                    if not user:
                        raise ValidationError(
                            'This account needs review before a creator page can be added. Contact support.'
                        )
                    from django.contrib.auth.models import User

                    user = User.objects.select_for_update().get(pk=user.pk)
                    existing = Creator.objects.filter(user=user).first()
                    if existing:
                        if existing.closed_at or existing.signup_pending:
                            raise ValidationError(
                                'This creator page is unavailable. Contact support before starting another page.'
                            )
                    else:
                        parts = form.cleaned_data['name'].split(' ', 1)
                        user.first_name, user.last_name = (
                            parts[0],
                            parts[1] if len(parts) > 1 else '',
                        )
                        user.save(update_fields=['first_name', 'last_name'])
                        _create_creator(user, form)
                creator_session(
                    request,
                    user,
                    authenticated_at=request.session.get('member_authenticated_at', 0),
                )
                request.session['account_view'] = 'creator'
                messages.success(
                    request,
                    'Your creator page is ready. Complete your setup before accepting payments.',
                )
                return redirect('analytics:dashboard_root')
            except ValidationError as error:
                form.add_error(None, error)
            except IntegrityError:
                form.add_error(
                    'page_address', 'This page address was just taken. Choose another one.'
                )
    return render(
        request,
        'accounts/creator_setup.html',
        {'form': form, 'email': email, 'page_address_prefix': page_address_prefix()},
    )
