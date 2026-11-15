from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.accounts.models import MagicLink
from apps.common.models import RateLimitCounter


class Command(BaseCommand):
    help = 'Remove expired sign-in tokens and throttling counters.'

    def handle(self, *args, **options):
        tokens, _ = MagicLink.objects.filter(expires_at__lt=timezone.now()).delete()
        counters, _ = RateLimitCounter.objects.filter(expires_at__lt=timezone.now()).delete()
        self.stdout.write(f'Removed {tokens} expired tokens and {counters} expired counters.')
