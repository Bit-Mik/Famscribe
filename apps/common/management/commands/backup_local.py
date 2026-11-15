from django.core.management.base import BaseCommand, CommandError

from apps.common.backups import backup_local


class Command(BaseCommand):
    help = 'Back up local SQLite plus private/legacy uploads. Use a quiet maintenance window.'

    def add_arguments(self, parser):
        parser.add_argument('--output', required=True)

    def handle(self, *args, **options):
        try:
            path = backup_local(options['output'])
        except OSError as error:
            raise CommandError(
                'Backup could not be written; check the output directory.'
            ) from error
        self.stdout.write(f'Backup created: {path}')
