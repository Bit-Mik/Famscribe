"""Minimal probes: readiness requires every shipped migration to be applied."""

from functools import lru_cache

from django.conf import settings
from django.db import DatabaseError, connection
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.recorder import MigrationRecorder
from django.http import JsonResponse
from django.views.decorators.http import require_GET


@lru_cache(maxsize=1)
def expected_migrations():
    return frozenset(MigrationLoader(None).disk_migrations)


def response(status, code=200):
    result = JsonResponse({'status': status}, status=code)
    result['Cache-Control'] = 'no-store'
    instance = getattr(settings, 'FAMSCRIBE_DEV_INSTANCE', '')
    if not settings.IS_PRODUCTION and instance:
        result['X-Famscribe-Dev-Instance'] = instance
    return result


@require_GET
def live(request):
    return response('alive')


@require_GET
def ready(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
            cursor.fetchone()
        applied = set(MigrationRecorder(connection).applied_migrations())
        if not expected_migrations().issubset(applied):
            return response('unavailable', 503)
    except (DatabaseError, OSError):
        # Details belong in operator diagnostics, never a public probe.
        return response('unavailable', 503)
    return response('ready')
