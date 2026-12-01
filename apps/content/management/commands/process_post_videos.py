import logging
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections
from django.db.utils import DatabaseError

from apps.content.video_jobs import process_next_video

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = 'Process queued post videos and remove completed source uploads.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--watch', action='store_true', help='Wait for new jobs after draining the queue.'
        )

    def handle(self, *args, **options):
        while True:
            if options['watch']:
                close_old_connections()
            try:
                if process_next_video():
                    continue
            except DatabaseError:
                if not options['watch']:
                    raise
                logger.exception('The video worker could not access its queue.')
            if not options['watch']:
                return
            time.sleep(5)
