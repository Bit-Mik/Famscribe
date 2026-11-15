from urllib.parse import quote

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand

from apps.analytics.models import Payout
from apps.analytics.services import apply_payout_status, execute_payout
from apps.payments.gateway import GatewayUnavailable, RazorpayGateway


class Command(BaseCommand):
    help = 'Show payout requests. --reconcile only reads known provider payouts; --execute disburses reserved funds.'

    def add_arguments(self, parser):
        parser.add_argument('--payout-id', type=int)
        modes = parser.add_mutually_exclusive_group()
        modes.add_argument('--execute', action='store_true')
        modes.add_argument('--reconcile', action='store_true')
        parser.add_argument('--limit', type=int, default=100)

    def handle(self, *args, **options):
        qs = Payout.objects.filter(status__in=['requested', 'processing']).order_by('requested_at')
        if options['payout_id']:
            qs = Payout.objects.filter(pk=options['payout_id'])
        for payout in qs[: max(1, options['limit'])]:
            try:
                if options['execute']:
                    payout = execute_payout(payout.pk)
                elif options['reconcile'] and payout.razorpay_payout_id:
                    apply_payout_status(
                        RazorpayGateway(payouts=True).request(
                            'GET', 'payouts/' + quote(payout.razorpay_payout_id, safe='')
                        )
                    )
                    payout.refresh_from_db()
                self.stdout.write(
                    f'{payout.pk}: {payout.status}; ₹{payout.amount_in_paise / 100:.2f}'
                )
            except (GatewayUnavailable, ValidationError) as error:
                self.stderr.write(f'{payout.pk}: {error}')
