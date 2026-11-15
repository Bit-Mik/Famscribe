"""Cache public discovery IDs only; recheck current visibility on every read."""

import json

from django.conf import settings
from django.core.cache import cache
from redis.exceptions import RedisError


class JSONSerializer:
    def dumps(self, value):
        return json.dumps(value).encode()

    def loads(self, value):
        return json.loads(value)


def suggested_creators(queryset, query=''):
    if query or not settings.CACHE_PUBLIC_DISCOVERY:
        return queryset[:10]
    key = 'explore:suggested-creator-ids:v1'
    try:
        ids = cache.get(key)
    except (RedisError, OSError):
        return queryset[:10]
    if ids is None:
        ids = list(queryset.values_list('pk', flat=True)[:10])
        try:
            cache.set(key, ids, timeout=60)
        except (RedisError, OSError):
            pass
    # Current DB filters still exclude suspended/inactive/unlisted creators.
    # No private content, rendered page, identity, balance or access is cached.
    return queryset.filter(pk__in=ids)[:10]
