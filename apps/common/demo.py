"""Explicit, idempotent fixtures for the isolated local preview only."""

import io
import json
import os
import secrets
import zipfile
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.management.base import CommandError
from django.db import transaction
from PIL import Image

from apps.accounts.models import Creator
from apps.content.models import Post
from apps.products.models import DigitalProduct, MembershipTier


def demo_directory():
    root = Path(getattr(settings, 'DEMO_ROOT', '/')).resolve()
    database = settings.DATABASES['default']
    if (
        not getattr(settings, 'IS_DEMO', False)
        or root == Path(settings.BASE_DIR).resolve()
        or not (root / '.famscribe-demo').is_file()
        or not database['ENGINE'].endswith('sqlite3')
        or Path(database['NAME']).resolve() != root / 'db.sqlite3'
    ):
        raise CommandError('Demo seeding requires the marked, isolated demo database.')
    return root


def sample_zip(title):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('readme.txt', f'{title}\n\nDisposable Famscribe sample content.\n')
    return ContentFile(buffer.getvalue(), name='sample.zip')


def sample_cover(color):
    buffer = io.BytesIO()
    Image.new('RGB', (960, 540), color).save(buffer, 'WEBP', quality=80)
    return ContentFile(buffer.getvalue(), name='sample.webp')


def seed_demo():
    root = demo_directory()
    credentials = root / 'credentials.json'
    marker = root / '.seeded'
    if marker.exists():
        return credentials
    if not credentials.exists():
        values = {
            'creator': {
                'username': 'demo-creator',
                'email': 'creator@example.test',
                'password': secrets.token_urlsafe(24),
            }
        }
        fd = os.open(credentials, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w') as stream:
            json.dump(values, stream, indent=2)
    account = json.loads(credentials.read_text())['creator']
    with transaction.atomic():
        user, created = get_user_model().objects.get_or_create(
            username=account['username'],
            defaults={
                'email': account['email'],
                'first_name': 'Demo',
                'last_name': 'Creator',
                'is_active': True,
            },
        )
        if created:
            user.set_password(account['password'])
            user.save(update_fields=['password'])
        creator, _ = Creator.objects.get_or_create(
            user=user,
            defaults={
                'slug': 'demo-creator',
                'bio': 'Sample stories, resources and a community for curious people.',
            },
        )
        if not creator.profile_picture:
            creator.profile_picture.save('avatar.webp', sample_cover('#805ad5'))
        if not creator.banner_image:
            creator.banner_image.save('banner.webp', sample_cover('#152a41'))
        for title, price, slot in [('Community', 0, 1), ('Studio', 9900, 2)]:
            tier, new = MembershipTier.objects.get_or_create(
                creator=creator,
                title=title,
                defaults={
                    'description': 'A fixed 30-day sample membership.',
                    'benefits': 'Creator updates\nMember posts',
                    'price_in_paise': price,
                    'active_slot': slot,
                },
            )
            if new:
                tier.cover_image.save(
                    'cover.webp', sample_cover('#245e67' if price == 0 else '#4c367b')
                )
        paid = MembershipTier.objects.get(creator=creator, title='Studio')
        for title, price in [('Starter resources', 0), ('Studio handbook', 14900)]:
            product, new = DigitalProduct.objects.get_or_create(
                creator=creator,
                title=title,
                defaults={
                    'description': 'A sample download for exploring the purchase and library flow.',
                    'price_in_paise': price,
                },
            )
            if new:
                product.digital_file.save('resources.zip', sample_zip(title), save=False)
                product.cover_image.save('cover.webp', sample_cover('#714933'), save=False)
                product.full_clean()
                product.save()
        Post.objects.get_or_create(
            creator=creator,
            title='Welcome to the community',
            defaults={
                'body': 'Explore the sample profile, join the free community and download the starter resources.'
            },
        )
        Post.objects.get_or_create(
            creator=creator,
            title='Inside the studio',
            defaults={
                'body': 'This sample post is available only to active Studio members.',
                'tier': paid,
                'public_teaser': 'A look at the process behind the next studio release.',
            },
        )
    marker.write_text('Sample fixtures created. Later restarts preserve edits.\n')
    return credentials
