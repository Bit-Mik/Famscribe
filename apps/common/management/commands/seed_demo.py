from django.core.management.base import BaseCommand

from apps.common.demo import seed_demo


class Command(BaseCommand):
    help = 'Seed only the isolated, marked demo database; preserve later edits.'

    def handle(self, *args, **options):
        credentials = seed_demo()
        self.stdout.write(f'Demo ready. Private login file: {credentials}')
