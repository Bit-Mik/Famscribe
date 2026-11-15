from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand

from apps.payments.gateway import GatewayUnavailable
from apps.payments.models import WalletTopUp
from apps.payments.wallet import reconcile_topup


class Command(BaseCommand):
    help = 'Inspect wallet funding; --recheck reads provider state and updates local credit/access. No provider writes.'

    def add_arguments(self, parser):
        parser.add_argument('--recheck', action='store_true')
        parser.add_argument('--topup-id', type=int)
        parser.add_argument('--limit', type=int, default=100)

    def handle(self, *args, **options):
        items = WalletTopUp.objects.filter(
            wallet__is_demo=getattr(settings, 'IS_DEMO', False)
        ).order_by('pk')
        if options['topup_id']:
            items = items.filter(pk=options['topup_id'])
        for topup in items[: min(500, max(1, options['limit']))]:
            if options['recheck'] and not topup.wallet.is_demo:
                try:
                    reconcile_topup(topup)
                except (ValidationError, GatewayUnavailable):
                    self.stderr.write(
                        f'{topup.pk}: funding remains unconfirmed or requires provider investigation.'
                    )
                    continue
            self.stdout.write(
                f'{topup.pk}: {topup.status}; credited {topup.credited_paise} paise.'
                + (' Read-only inspection.' if not options['recheck'] else '')
            )
