from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand

from apps.common.security import creator_write_lock
from apps.payments.gateway import GatewayUnavailable
from apps.payments.models import Transaction
from apps.payments.services import grant_membership, process_successful_payment


class Command(BaseCommand):
    help = 'Read provider payment/transfer state and reconcile local access and earnings. No money is moved.'

    def add_arguments(self, parser):
        parser.add_argument('--transaction-id', type=int)
        parser.add_argument('--limit', type=int, default=100)

    def handle(self, *args, **options):
        qs = Transaction.objects.order_by('created_at', 'pk')
        if options['transaction_id']:
            qs = qs.filter(pk=options['transaction_id'])
        else:
            qs = qs.exclude(status=Transaction.Status.DISPUTED)
        for txn in qs[: max(1, options['limit'])]:
            try:
                if txn.payment_source == 'wallet':
                    self.stdout.write(
                        f'{txn.pk}: wallet-funded; reconcile its funding records instead.'
                    )
                    continue
                if txn.total_amount_paid == 0 and txn.status == Transaction.Status.SUCCESSFUL:
                    with creator_write_lock(txn.creator_id):
                        grant_membership(txn)
                        txn.funds_reconciled = True
                        txn.save(update_fields=['funds_reconciled'])
                elif txn.gateway_transaction_id:
                    process_successful_payment(txn.gateway_transaction_id)
                else:
                    self.stdout.write(
                        f'{txn.pk}: no gateway order; kept unconfirmed, requires manual provider investigation.'
                    )
                    continue
                self.stdout.write(f'{txn.pk}: reconciled')
            except (GatewayUnavailable, ValidationError) as error:
                self.stderr.write(f'{txn.pk}: {error}')
