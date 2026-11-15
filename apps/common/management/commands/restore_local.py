from django.core.management.base import BaseCommand

from apps.common.backups import restore_local


class Command(BaseCommand):
    help = 'Validate and restore a local backup into a new isolated directory only.'

    def add_arguments(self, parser):
        parser.add_argument('--archive', required=True)
        parser.add_argument('--destination', required=True)

    def handle(self, *args, **options):
        path = restore_local(options['archive'], options['destination'])
        self.stdout.write(f'Backup verified and restored: {path}')
