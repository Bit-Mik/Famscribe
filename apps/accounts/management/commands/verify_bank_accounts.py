from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import BankAccount
from apps.accounts.services import verify_bank_account_penny_drop
from apps.payments.gateway import GatewayUnavailable


class Command(BaseCommand):
    help = 'Inspect one bank submission; --execute performs provider verification only after manual approval.'

    def add_arguments(self, parser):
        parser.add_argument('--bank-id', type=int, required=True)
        parser.add_argument('--execute', action='store_true')

    def handle(self, *args, **options):
        try:
            bank = BankAccount.objects.get(pk=options['bank_id'])
        except BankAccount.DoesNotExist:
            raise CommandError('Bank submission not found.')
        if options['execute']:
            try:
                verify_bank_account_penny_drop(bank)
            except (ValidationError, GatewayUnavailable) as error:
                raise CommandError(str(error)) from error
            bank.refresh_from_db()
        self.stdout.write(
            f'{bank.pk}: {bank.get_review_status_display()}; provider verified: {bank.is_verified}'
        )
