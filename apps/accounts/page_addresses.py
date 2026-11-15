"""Public page addresses are checked against the current database."""

import secrets

from django.conf import settings
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils.text import slugify


def page_address_prefix():
    path = reverse('accounts:creator_profile', args=['page-placeholder'])
    return settings.PUBLIC_BASE_URL.rstrip('/') + path.removesuffix('page-placeholder/')


RESERVED_SLUGS = frozenset(
    {
        'admin',
        'dashboard',
        'explore',
        'login',
        'logout',
        'signup',
        'register',
        'settings',
        'api',
        'static',
        'media',
        'help',
        'support',
        'about',
        'terms',
        'privacy',
        'contact',
        'blog',
        'shop',
        'store',
        'chat',
        'messages',
        'notifications',
        'analytics',
        'kyc',
        'payments',
        'search',
        'feed',
        'home',
        'creator',
        'creators',
        'user',
        'users',
        'account',
        'accounts',
        'profile',
        'profiles',
        'famscribe',
        'www',
        'mail',
        'email',
        'billing',
        'subscriptions',
        'membership',
        'memberships',
        'earnings',
        'payouts',
        'audience',
        'posts',
        'content',
    }
)


def suggest_page_address(name):
    """Suggest an available address; the unique database constraint still claims it."""
    base = slugify(name)[:50].rstrip('-_')
    if len(base) < 3:
        base = 'creator'
    if base in RESERVED_SLUGS:
        base = base[:45] + '-page'
    if base != 'creator' and is_slug_available(base)['available']:
        return base
    for _ in range(10):
        address = base[:41].rstrip('-_') + '-' + secrets.token_hex(4)
        if is_slug_available(address)['available']:
            return address
    raise ValidationError('We could not choose a page address. Please try again.')


def is_slug_available(slug: str) -> dict:
    """
    Check a public page address against reserved names and current creators.

    Returns a dict with:
        - available (bool): Whether the slug can be claimed.
        - reason (str): Human-readable explanation if unavailable.

    The database is authoritative, including changes made by another worker.
    """
    from django.utils.text import slugify as django_slugify

    from apps.accounts.models import Creator

    # Normalize
    slug = slug.lower().strip()
    clean_slug = django_slugify(slug)

    if not clean_slug:
        return {'available': False, 'reason': 'Page address cannot be empty.'}

    if len(clean_slug) < 3:
        return {'available': False, 'reason': 'Page address must be at least 3 characters.'}

    if len(clean_slug) > 50:
        return {'available': False, 'reason': 'Page address must be 50 characters or fewer.'}

    # Check reserved names (instant, no DB)
    if clean_slug in RESERVED_SLUGS:
        return {'available': False, 'reason': 'This page address is reserved.'}

    exists = Creator.objects.filter(slug=clean_slug).exists()
    return {
        'available': not exists,
        'reason': 'This page address is already taken.' if exists else 'Page address is available!',
    }
