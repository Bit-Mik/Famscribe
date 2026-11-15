from uuid import uuid4

from django.conf import settings
from django.core.cache import cache
from django.core.management.base import BaseCommand, CommandError
from redis.exceptions import RedisError


class Command(BaseCommand):
    help = 'Check configured Redis with a temporary key, without altering application data.'

    def handle(self, *args, **options):
        if settings.CACHES['default']['BACKEND'] != 'django.core.cache.backends.redis.RedisCache':
            raise CommandError('Configure REDIS_URL before checking the shared cache.')
        key = 'health:probe:' + uuid4().hex
        try:
            cache.set(key, 'famscribe-cache-check', timeout=10)
            if cache.get(key) != 'famscribe-cache-check':
                raise CommandError('Redis read/write check failed.')
            cache.delete(key)
        except (RedisError, OSError):
            raise CommandError(
                'Redis is unavailable. Check the private cache connection configuration.'
            ) from None
        self.stdout.write('Redis read/write check passed; temporary key removed.')
