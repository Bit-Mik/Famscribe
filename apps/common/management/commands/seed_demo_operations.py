"""Provision a separate local operator with review permissions and private credentials."""

import json
import os
import secrets

from django.conf import settings
from django.contrib.auth.models import Permission, User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction


class Command(BaseCommand):
    help = 'Create a local demo operations account; never changes production users or creator permissions.'

    def handle(self, *args, **options):
        if not getattr(settings, 'IS_DEMO', False):
            raise CommandError(
                'Operations demo credentials are available only in isolated demo settings.'
            )
        root = settings.DEMO_ROOT
        credentials = root / 'operations-credentials.json'
        if credentials.is_symlink():
            raise CommandError('Credentials must be a regular private file.')
        if credentials.exists():
            data = json.loads(credentials.read_text())
            user = User.objects.filter(
                pk=data.get('user_id'),
                username=data.get('username'),
                is_staff=True,
                is_superuser=False,
            ).first()
            if not user or not user.check_password(data.get('password', '')):
                raise CommandError(
                    'Existing operations credentials do not match. Review them before provisioning another account.'
                )
            self.stdout.write(f'Existing local operations credentials: {credentials}')
            return
        username = 'demo-operations'
        if User.objects.filter(username=username).exists():
            raise CommandError(
                'This username already exists without managed credentials. It was left unchanged.'
            )
        codes = {
            'accounts': [
                'view_creator',
                'change_creator',
                'view_bankaccount',
                'review_bankaccount',
                'view_bankreview',
                'view_creatoraction',
            ],
            'common': ['view_supportticket', 'change_supportticket', 'view_supportmessage'],
            'payments': [
                'view_wallet',
                'change_wallet',
                'view_walletentry',
                'view_wallettopup',
                'view_walletsubscription',
                'view_walletallocation',
                'view_walletreview',
                'view_transaction',
                'change_transaction',
            ],
            'analytics': ['view_payout'],
            'content': ['view_post', 'change_post'],
            'products': [
                'view_membershiptier',
                'change_membershiptier',
                'view_digitalproduct',
                'change_digitalproduct',
            ],
        }
        selected = []
        for app, names in codes.items():
            permissions = list(
                Permission.objects.filter(content_type__app_label=app, codename__in=names)
            )
            if len(permissions) != len(names):
                raise CommandError(
                    'Required review permissions are missing. Apply demo migrations first.'
                )
            selected.extend(permissions)
        password = secrets.token_urlsafe(24)
        with transaction.atomic():
            user = User.objects.create_user(
                username, 'operations@example.test', password, is_staff=True
            )
            user.user_permissions.set(selected)
            fd = os.open(credentials, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, 'w') as stream:
                json.dump(
                    {
                        'username': username,
                        'password': password,
                        'user_id': user.pk,
                        'url': '/admin/',
                        'environment': 'local demo only',
                    },
                    stream,
                    indent=2,
                )
        self.stdout.write(f'Local operations credentials saved privately: {credentials}')
