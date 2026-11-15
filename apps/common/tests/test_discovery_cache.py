from unittest.mock import patch

from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from redis.exceptions import ConnectionError

from apps.common.test_support import ProjectTestCase


@override_settings(
    CACHE_PUBLIC_DISCOVERY=True,
    CACHES={
        'default': {
            'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
            'LOCATION': 'discovery-test',
        }
    },
)
class DiscoveryCacheTests(ProjectTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()

    def test_warm_suggestions_recheck_suspension_and_never_cache_private_content(self):
        page = self.client.get(reverse('home'))
        self.assertEqual(list(page.context['suggested_creators']), [self.creator])
        self.assertEqual(cache.get('explore:suggested-creator-ids:v1'), [self.creator.pk])
        self.creator.suspended_at = timezone.now()
        self.creator.save()
        page = self.client.get(reverse('home'))
        self.assertEqual(list(page.context['suggested_creators']), [])
        self.assertNotContains(page, self.product.title)

    def test_cache_failure_falls_back_without_breaking_explore(self):
        with patch(
            'apps.common.discovery_cache.cache.get',
            side_effect=ConnectionError('cache unavailable'),
        ):
            page = self.client.get(reverse('home'))
        self.assertEqual(page.status_code, 200)
        self.assertEqual(list(page.context['suggested_creators']), [self.creator])
        with patch(
            'apps.common.discovery_cache.cache.set',
            side_effect=ConnectionError('cache unavailable'),
        ):
            self.assertEqual(self.client.get(reverse('home')).status_code, 200)

    def test_search_does_not_reuse_unfiltered_suggestions(self):
        self.client.get(reverse('home'))
        page = self.client.get(reverse('home'), {'q': 'unmatched-query'})
        self.assertEqual(list(page.context['suggested_creators']), [])
