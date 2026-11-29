from botocore.exceptions import BotoCoreError, ClientError
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand, CommandError

from apps.common.r2_budget import R2BudgetExceeded
from apps.common.storage import BudgetedR2Storage


class Command(BaseCommand):
    help = 'Verify a dedicated R2 bucket is empty before starting usage accounting.'

    def handle(self, *args, **options):
        if not isinstance(default_storage, BudgetedR2Storage):
            raise CommandError('Enable Cloudflare R2 before initializing its budget.')
        try:
            default_storage.verify_empty_bucket()
        except R2BudgetExceeded as error:
            raise CommandError(str(error)) from None
        except (BotoCoreError, ClientError):
            raise CommandError(
                'Could not check the R2 bucket. Check its endpoint and credentials.'
            ) from None
        self.stdout.write(self.style.SUCCESS('R2 usage budget is ready.'))
