from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.payments.models import WalletSubscription
from apps.payments.renewals import activate_checkout, pending_activations
from apps.payments.wallet import renew_subscription


class Command(BaseCommand):
    help = 'List due opted-in wallet renewals; --execute processes a bounded batch with no provider calls.'

    def add_arguments(self, parser):
        parser.add_argument('--execute', action='store_true')
        parser.add_argument('--limit', type=int, default=100)

    def handle(self, *args, **options):
        if options['execute'] and not settings.WALLET_ENABLED:
            raise CommandError('Wallet payments are disabled.')
        pending = pending_activations(min(500, max(1, options['limit'])))
        if options['execute']:
            for transaction_id in pending:
                activate_checkout(transaction_id)
        ids = list(
            WalletSubscription.objects.filter(
                enabled=True,
                wallet__is_demo=getattr(settings, 'IS_DEMO', False),
                next_due_at__lte=timezone.now(),
            )
            .order_by('next_due_at', 'pk')
            .values_list('pk', flat=True)[: min(500, max(1, options['limit']))]
        )
        count = sum(bool(renew_subscription(pk)) for pk in ids) if options['execute'] else 0
        self.stdout.write(
            f'{len(ids)} due renewals; {count} processed.'
            + f' {len(pending)} checkout consents awaiting activation.'
            + (' Read-only inspection.' if not options['execute'] else '')
        )
