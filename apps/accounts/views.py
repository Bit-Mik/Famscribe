from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction, IntegrityError
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_GET, require_POST

from apps.accounts.models import Creator
from apps.accounts.forms import CreatorSettingsForm, CreatorSignupForm, BankAccountForm, KycSubmissionForm
from apps.accounts import services
from apps.common.security import buyer_email, creator_required, owns_creator, normalize_email, safe_next, rate_limit
from apps.products.models import MembershipTier, DigitalProduct
from apps.content.models import Post
from apps.payments.models import Transaction, MembershipPeriod
from apps.payments.services import active_memberships
from apps.payments.gateway import GatewayUnavailable


@xframe_options_sameorigin
@require_GET
def creator_profile_view(request, slug):
    creator = get_object_or_404(Creator.objects.select_related('user'), slug=slug, user__is_active=True)
    email = buyer_email(request)
    is_owner = owns_creator(request, creator.pk)
    tier_ids = set(active_memberships(email, creator).values_list('tier_id', flat=True)) if email else set()
    posts_page = Paginator(Post.objects.filter(creator=creator).select_related('tier').order_by('-created_at', '-pk'), 20).get_page(request.GET.get('posts_page'))
    feed_data = []
    for post in posts_page:
        unlocked = is_owner or post.tier_id is None or post.tier_id in tier_ids
        if not unlocked:
            post.body = ''
            post.media_file = None
        feed_data.append({'post': post, 'is_unlocked': unlocked})
    owned_ids = set(Transaction.objects.filter(creator=creator, buyer_email=email, product__isnull=False,
        status=Transaction.Status.SUCCESSFUL, captured_at__isnull=False).values_list('product_id', flat=True)) if email else set()
    products_page = Paginator(DigitalProduct.objects.filter(creator=creator, is_active=True).order_by('-created_at', '-pk'), 12).get_page(request.GET.get('products_page'))
    products_data = []
    for product in products_page:
        unlocked = is_owner or product.price_in_paise == 0 or product.pk in owned_ids
        if not unlocked:
            product.preview_image = None
        products_data.append({'product': product, 'is_unlocked': unlocked})
    return render(request, 'accounts/profile.html', {'creator': creator, 'tiers': creator.tiers.filter(is_active=True),
        'feed_data': feed_data, 'products_data': products_data, 'visitor_email': email,
        'posts_page': posts_page, 'products_page': products_page, 'embed': request.GET.get('embed')})


def creator_login_view(request):
    if request.user.is_authenticated:
        return redirect('analytics:dashboard_root') if hasattr(request.user, 'creator_profile') else redirect('home')
    form = AuthenticationForm(request, data=request.POST or None)
    if request.method == 'POST':
        if not rate_limit('creator-login', request.META.get('REMOTE_ADDR', ''), limit=15, seconds=900):
            form.add_error(None, 'Too many attempts. Try again later.')
        elif form.is_valid():
            user = form.get_user()
            if not hasattr(user, 'creator_profile'):
                form.add_error(None, 'A creator account is required.')
            else:
                login(request, user)
                return redirect(safe_next(request, request.GET.get('next'), reverse('analytics:dashboard_root')))
    return render(request, 'accounts/login.html', {'form': form})


@require_POST
def creator_logout_view(request):
    logout(request)
    return redirect('accounts:creator_login')


@creator_required
def settings_dashboard_view(request):
    form = CreatorSettingsForm(request.POST or None, request.FILES or None, instance=request.creator)
    if request.method == 'POST' and form.is_valid():
        try:
            form.save()
        except (ValidationError, IntegrityError):
            form.add_error(None, 'These settings could not be saved. Check the profile address and uploaded images.')
            return render(request, 'accounts/dashboard_settings.html', {'form': form}, status=400)
        messages.success(request, 'Settings updated.')
        return redirect('accounts:settings_dashboard')
    return render(request, 'accounts/dashboard_settings.html', {'form': form})


@creator_required
def kyc_onboarding_redirect_view(request):
    return render(request, 'accounts/kyc_mock_verification.html', {'form': KycSubmissionForm(instance=request.creator)})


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
    return render(request, 'accounts/kyc_mock_verification.html', {'form': form}, status=400)


@creator_required
@require_POST
def add_bank_account_view(request):
    form = BankAccountForm(request.POST)
    if form.is_valid():
        bank = services.save_bank_account(request.creator, form.cleaned_data)
        try:
            services.verify_bank_account_penny_drop(bank)
            messages.success(request, 'Bank verification submitted. We will update its status after the provider responds.')
        except GatewayUnavailable as error:
            messages.error(request, str(error))
    else:
        messages.error(request, 'Please correct your bank details: ' + '; '.join(str(e) for errors in form.errors.values() for e in errors))
    return redirect('analytics:payouts')


@require_GET
def explore_view(request):
    public_posts = Post.objects.filter(tier__isnull=True, creator__user__is_active=True).select_related('creator__user').order_by('-created_at')[:30]
    creators = Creator.objects.filter(user__is_active=True).filter(Q(tiers__is_active=True) | Q(posts__isnull=False) | Q(products__is_active=True)).distinct().select_related('user').order_by('-created_at')
    return render(request, 'accounts/explore.html', {'page_obj': Paginator(creators, 10).get_page(request.GET.get('page')), 'public_posts': public_posts})


@require_GET
def check_slug_view(request):
    from django.utils.text import slugify
    from apps.accounts.bloom import is_slug_available
    slug = slugify(request.GET.get('slug', '').strip())
    creator = getattr(request.user, 'creator_profile', None) if request.user.is_authenticated else None
    result = {'available': True, 'reason': 'This is your current username.'} if creator and creator.slug == slug else is_slug_available(slug)
    return JsonResponse({**result, 'slug': slug})


@require_GET
def buyer_settings_view(request):
    email = buyer_email(request)
    if not email:
        return redirect(reverse('accounts:buyer_signin') + '?' + urlencode({'next': request.path}))
    txns = Transaction.objects.filter(buyer_email=email).select_related('creator__user', 'tier', 'product', 'membership_period').order_by('-created_at', '-pk')
    successful = txns.filter(status=Transaction.Status.SUCCESSFUL, captured_at__isnull=False)
    return render(request, 'accounts/buyer_settings.html', {'buyer_email': email,
        'memberships': Paginator(txns.filter(tier__isnull=False), 20).get_page(request.GET.get('memberships_page')), 'products': Paginator(successful.filter(product__isnull=False), 20).get_page(request.GET.get('products_page')),
        'transactions': Paginator(txns, 30).get_page(request.GET.get('page'))})


@require_POST
def request_magic_link_view(request):
    from apps.payments.views import request_data
    try:
        data = request_data(request)
        email = normalize_email(data.get('email', ''))
        if not rate_limit('magic-ip', request.META.get('REMOTE_ADDR', ''), 20, 900) or not rate_limit('magic-email', email, 5, 900):
            return JsonResponse({'error': 'Please wait before requesting another link.'}, status=429)
        pending = User.objects.filter(email__iexact=email, is_active=False, creator_profile__signup_pending=True, creator_profile__closed_at__isnull=True).first()
        services.send_signin_link(email, safe_next(request, data.get('next', '/')), purpose='creator' if pending else 'buyer', user=pending)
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
    if row.purpose == 'creator':
        if not row.user or normalize_email(row.user.email) != row.email:
            messages.error(request, 'The account associated with this link has changed.')
            return redirect('accounts:creator_login')
        with transaction.atomic():
            creator = Creator.objects.select_for_update().filter(user=row.user, signup_pending=True, closed_at__isnull=True).first()
            if creator is None:
                messages.error(request, 'This activation link is no longer valid.')
                return redirect('accounts:creator_login')
            creator.signup_pending = False
            creator.save(update_fields=['signup_pending'])
            row.user.is_active = True
            row.user.save(update_fields=['is_active'])
        login(request, row.user, backend='django.contrib.auth.backends.ModelBackend')
    services.establish_buyer_session(request, row.email)
    return redirect(safe_next(request, request.GET.get('next'), '/'))


@require_POST
def buyer_logout_view(request):
    request.session.pop('buyer_identity_id', None)
    request.session.pop('buyer_email', None)
    request.session.cycle_key()
    return redirect('home')


def buyer_signin_view(request):
    from django import forms
    form = forms.Form()
    form.fields['email'] = forms.EmailField()
    form.fields['next'] = forms.CharField(widget=forms.HiddenInput(), required=False, initial=safe_next(request, request.GET.get('next')))
    if request.method == 'POST':
        form = type('SignInForm', (forms.Form,), {'email': forms.EmailField(), 'next': forms.CharField(required=False, widget=forms.HiddenInput())})(request.POST)
        if form.is_valid():
            email = normalize_email(form.cleaned_data['email'])
            if not rate_limit('signin', request.META.get('REMOTE_ADDR', ''), 10, 900) or not rate_limit('magic-email', email, 5, 900):
                form.add_error(None, 'Please wait before requesting another link.')
            else:
                try:
                    pending = User.objects.filter(email__iexact=email, is_active=False, creator_profile__signup_pending=True, creator_profile__closed_at__isnull=True).first()
                    services.send_signin_link(email, safe_next(request, form.cleaned_data.get('next')), purpose='creator' if pending else 'buyer', user=pending)
                    messages.success(request, 'Check your email for the sign-in link.')
                    return redirect('accounts:buyer_signin')
                except services.EmailDeliveryError as error:
                    form.add_error(None, str(error))
    return render(request, 'accounts/auth_form.html', {'form': form, 'heading': 'Sign in with email', 'button': 'Send sign-in link'})


def creator_signup_view(request):
    form = CreatorSignupForm(request.POST or None)
    if request.method == 'POST':
        if not rate_limit('signup', request.META.get('REMOTE_ADDR', ''), 5, 900):
            form.add_error(None, 'Please wait before trying again.')
        elif form.is_valid():
            try:
                user = services.register_creator(form)
            except (ValidationError, IntegrityError):
                form.add_error(None, 'This username, email, or profile address is already registered.')
                return render(request, 'accounts/auth_form.html', {'form': form, 'heading': 'Create your creator account', 'button': 'Create account'})
            try:
                services.send_signin_link(user.email, reverse('analytics:dashboard_root'), purpose='creator', user=user)
            except services.EmailDeliveryError:
                messages.error(request, 'Your account was saved, but the email could not be sent. Request another sign-in link shortly.')
            else:
                messages.success(request, 'Check your email to activate your creator account.')
            return redirect('accounts:buyer_signin')
    return render(request, 'accounts/auth_form.html', {'form': form, 'heading': 'Create your creator account', 'button': 'Create account'})


@creator_required
@require_POST
def deactivate_creator_view(request):
    if not request.user.check_password(request.POST.get('password', '')):
        messages.error(request, 'Enter your current password to close your account.')
        return redirect('accounts:settings_dashboard')
    services.deactivate_creator(request.creator)
    logout(request)
    messages.success(request, 'Your creator account is closed. Purchase and financial records are retained.')
    return redirect('home')


@require_POST
def cancel_membership_view(request, tier_id):
    email = buyer_email(request)
    if not email:
        return JsonResponse({'error': 'Sign in first.'}, status=401)
    MembershipPeriod.objects.filter(tier_id=tier_id, buyer_email=email, revoked_at__isnull=True).update(revoked_at=timezone.now())
    messages.success(request, 'Membership access ended. You can purchase a new period whenever you choose.')
    return redirect('accounts:buyer_settings')


from django.contrib.auth.views import PasswordResetView

class ThrottledPasswordResetView(PasswordResetView):
    def post(self, request, *args, **kwargs):
        if not rate_limit('password-reset', request.META.get('REMOTE_ADDR', ''), 5, 900):
            return JsonResponse({'error': 'Please wait before requesting another recovery email.'}, status=429)
        try:
            return super().post(request, *args, **kwargs)
        except Exception:
            form = self.get_form()
            form.add_error(None, 'Recovery email could not be sent. Please try again later.')
            return self.form_invalid(form)
