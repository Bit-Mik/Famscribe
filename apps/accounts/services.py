import hashlib
import secrets
from datetime import timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import BuyerIdentity, MagicLink, Creator, BankAccount
from apps.common.security import normalize_email, creator_write_lock
from apps.common.utils import compress_image_to_webp, money_to_paise
from apps.payments.gateway import RazorpayGateway, GatewayUnavailable


class EmailDeliveryError(Exception):
    pass


def generate_magic_link_token(email, purpose='buyer', user=None):
    email = normalize_email(email)
    token = secrets.token_urlsafe(32)
    MagicLink.objects.create(token_digest=hashlib.sha256(token.encode()).hexdigest(), email=email,
        purpose=purpose, user=user, expires_at=timezone.now() + timedelta(minutes=15))
    return token


def consume_magic_link(token, max_age=900):
    if not isinstance(token, str) or len(token) > 256:
        return None
    now = timezone.now()
    row = MagicLink.objects.filter(token_digest=hashlib.sha256(token.encode()).hexdigest(), used_at__isnull=True,
        expires_at__gt=now, created_at__gte=now - timedelta(seconds=max_age)).first()
    if row is None:
        return None
    with transaction.atomic():
        if not MagicLink.objects.filter(pk=row.pk, used_at__isnull=True, expires_at__gt=now).update(used_at=now):
            return None
        return row


def verify_magic_link_token(token, max_age=900):
    row = consume_magic_link(token, max_age)
    return row.email if row else None


def send_signin_link(email, next_url='/', purpose='buyer', user=None):
    token = generate_magic_link_token(email, purpose=purpose, user=user)
    url = settings.PUBLIC_BASE_URL + reverse('accounts:verify_magic_link') + '?' + urlencode({'token': token, 'next': next_url})
    try:
        sent = send_mail('Sign in to Famscribe', f'Open this link to verify your email and sign in:\n\n{url}\n\nIt expires in 15 minutes and works once.',
            settings.DEFAULT_FROM_EMAIL, [normalize_email(email)], fail_silently=False)
        if sent != 1:
            raise EmailDeliveryError
    except Exception as error:
        MagicLink.objects.filter(token_digest=hashlib.sha256(token.encode()).hexdigest()).delete()
        raise EmailDeliveryError('We could not send the email. Please try again shortly.') from error


def establish_buyer_session(request, email):
    email = normalize_email(email)
    identity, _ = BuyerIdentity.objects.update_or_create(email=email, defaults={'verified_at': timezone.now()})
    request.session.cycle_key()
    request.session.pop('buyer_email', None)
    request.session['buyer_identity_id'] = str(identity.pk)
    request._verified_buyer_email = email


@transaction.atomic
def register_creator(form):
    from apps.common.models import RateLimitCounter
    from django.contrib.auth.models import User
    from django.db.models import F
    email = normalize_email(form.cleaned_data['email'])
    key = 'signup:' + hashlib.sha256(email.encode()).hexdigest()
    lock, _ = RateLimitCounter.objects.get_or_create(key=key, defaults={'expires_at': timezone.now() + timedelta(days=1)})
    RateLimitCounter.objects.filter(pk=lock.pk).update(count=F('count') + 1)
    if User.objects.filter(email__iexact=email).exists():
        raise ValidationError('This email is already registered.')
    user = form.save(commit=False)
    user.email = normalize_email(form.cleaned_data['email'])
    user.is_active = False
    user.save()
    Creator.objects.create(user=user, slug=form.cleaned_data['slug'], signup_pending=True)
    return user


def save_creator_settings(creator, data):
    with creator_write_lock(creator.pk):
        creator.chat_price_in_paise = money_to_paise(data.get('chat_price_in_inr') or 0)
        for field in ('profile_picture', 'banner_image'):
            image = data.get(field)
            if image and not getattr(image, '_committed', False):
                setattr(creator, field, compress_image_to_webp(image))
        creator.save(update_fields=['slug', 'bio', 'profile_picture', 'banner_image', 'twitter_url', 'instagram_url', 'youtube_url', 'website_url', 'is_chat_enabled', 'chat_price_in_paise', 'updated_at'])
        parts = (data.get('name') or '').split(' ', 1)
        creator.user.first_name = parts[0]
        creator.user.last_name = parts[1] if len(parts) > 1 else ''
        creator.user.save(update_fields=['first_name', 'last_name'])
        return creator


def save_bank_account(creator, data):
    with creator_write_lock(creator.pk):
        bank, _ = BankAccount.objects.update_or_create(creator=creator, defaults={**data,
            'is_verified': False, 'contact_id': '', 'fund_account_id': '', 'validation_id': '', 'verification_error': ''})
    return bank


def verify_bank_account_penny_drop(bank_account):
    gateway = RazorpayGateway(payouts=True)
    fingerprint = {field: getattr(bank_account, field) for field in ('account_holder_name', 'account_number', 'ifsc_code')}

    def save_current(**values):
        with creator_write_lock(bank_account.creator_id):
            changed = BankAccount.objects.filter(pk=bank_account.pk, **fingerprint).update(**values)
            if not changed:
                raise GatewayUnavailable('Bank details changed during verification. Verify the current details again.')
            for field, value in values.items():
                setattr(bank_account, field, value)

    try:
        contact = gateway.create_contact(bank_account.account_holder_name, bank_account.creator.user.email, str(bank_account.creator_id))
        save_current(contact_id=contact['id'])
        account = gateway.create_fund_account(contact['id'], bank_account.account_holder_name,
            bank_account.account_number, bank_account.ifsc_code)
        save_current(fund_account_id=account['id'])
        result = gateway.validate_fund_account(account['id'])
        save_current(validation_id=result['id'])
        apply_bank_verification(result)
        return result
    except (GatewayUnavailable, KeyError, TypeError):
        message = 'Provider verification is unavailable. Current details remain unverified; retry verification.'
        BankAccount.objects.filter(pk=bank_account.pk, **fingerprint).update(verification_error=message)
        raise GatewayUnavailable(message)


def apply_bank_verification(entity):
    validation_id = entity.get('id')
    fund = entity.get('fund_account', {})
    results = entity.get('results', {})
    if not isinstance(fund, dict) or not isinstance(results, dict):
        raise ValidationError('Invalid bank verification event.')
    fund_id = entity.get('fund_account_id') or fund.get('id')
    if not validation_id or not fund_id:
        return
    verified = entity.get('status') == 'completed' and results.get('account_status') == 'active'
    BankAccount.objects.filter(validation_id=validation_id, fund_account_id=fund_id).update(
        is_verified=verified, verification_error='' if verified else 'The provider could not verify this account.')


def submit_kyc(creator, form):
    with creator_write_lock(creator.pk):
        creator = form.save(commit=False)
        creator.kyc_status = Creator.KycStatus.PENDING
        creator.save(update_fields=['kyc_id_type', 'kyc_id_number', 'kyc_id_document', 'kyc_status', 'updated_at'])
    return creator


def deactivate_creator(creator):
    with creator_write_lock(creator.pk):
        creator.closed_at = timezone.now()
        creator.signup_pending = False
        creator.save(update_fields=['closed_at', 'signup_pending', 'updated_at'])
        creator.user.is_active = False
        creator.user.save(update_fields=['is_active'])
        creator.products.update(is_active=False)
        # Keep tiers and historical financial records. Public routes reject the inactive owner.
