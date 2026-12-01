from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Creator
from apps.common.test_support import ProjectTestCase
from apps.content.models import Post


class ExploreTests(ProjectTestCase):
    def setUp(self):
        super().setUp()
        self.photo = Post.objects.create(
            creator=self.creator,
            title='Mountain light',
            body='A morning outside.',
            media_file='post_media/mountain.JPG',
        )
        self.video = Post.objects.create(
            creator=self.creator,
            title='Studio tour',
            body='Behind the scenes.',
            media_file='post_media/studio.WEBM',
        )
        self.note = Post.objects.create(
            creator=self.creator, title='A small thought', body='Keep creating.'
        )
        self.document = Post.objects.create(
            creator=self.creator,
            title='Field guide',
            body='Take this with you.',
            media_file='post_media/guide.pdf',
        )
        self.private = Post.objects.create(
            creator=self.creator,
            tier=self.tier,
            title='Private mountain',
            body='A secret membership story.',
            media_file='post_media/private.jpg',
        )
        inactive = Creator.objects.create(
            user=User.objects.create_user('inactive', is_active=False), slug='inactive'
        )
        Post.objects.create(
            creator=inactive, title='Hidden mountain', body='A closed account story.'
        )

    def test_explore_and_search_never_disclose_private_or_inactive_posts(self):
        for parameters in [{}, {'q': 'mountain'}, {'q': 'secret'}, {'type': 'photos'}]:
            response = self.client.get(reverse('home'), parameters)
            self.assertEqual(response.status_code, 200)
            for hidden in [
                'Private mountain',
                'A secret membership story.',
                'post_media/private.jpg',
                'Hidden mountain',
                'A closed account story.',
            ]:
                self.assertNotContains(response, hidden)
        response = self.client.get(reverse('home'), {'q': 'MOUNTAIN'})
        self.assertEqual(list(response.context['public_posts']), [self.photo])

    def test_filters_classify_files_and_render_the_right_media(self):
        for kind, expected in [
            ('photos', [self.photo]),
            ('videos', [self.video]),
            ('notes', [self.document, self.note]),
        ]:
            response = self.client.get(reverse('home'), {'type': kind})
            self.assertEqual(list(response.context['public_posts']), expected)
        response = self.client.get(reverse('home'), {'type': 'videos'})
        self.assertContains(response, f'data-play-video href="{self.video.media_file.url}"')
        self.assertContains(response, 'preload="none"')
        self.assertNotContains(response, '<source src=')
        self.assertNotContains(response, '<img class="explore-tile-media"')
        response = self.client.get(reverse('home'), {'type': 'notes'})
        self.assertContains(response, 'Download attachment')

    def test_creator_search_includes_bio_and_name_with_page_address_fallback(self):
        self.creator.bio = 'Landscape photographer'
        self.creator.save(update_fields=['bio'])
        response = self.client.get(reverse('home'), {'type': 'creators', 'q': 'landscape'})
        self.assertEqual(list(response.context['page_obj']), [self.creator])
        self.assertContains(response, f'<h3>{self.creator.slug}</h3>', html=True)
        self.assertNotContains(response, 'inactive')
        response = self.client.get(reverse('home'), {'q': 'artist'})
        self.assertEqual(len(response.context['public_posts']), 4)

    def test_pagination_keeps_query_and_filter_and_stable_order(self):
        Post.objects.bulk_create(
            [
                Post(creator=self.creator, title=f'Print {index}', body='Print story')
                for index in range(26)
            ]
        )
        Post.objects.filter(title__startswith='Print').update(created_at=timezone.now())
        first = self.client.get(reverse('home'), {'q': 'Print', 'type': 'notes'})
        second = self.client.get(reverse('home'), {'q': 'Print', 'type': 'notes', 'page': 2})
        self.assertEqual(len(first.context['page_obj']), 24)
        self.assertEqual(len(second.context['page_obj']), 2)
        self.assertTrue(set(first.context['page_obj']).isdisjoint(second.context['page_obj']))
        self.assertContains(first, '?q=Print&amp;type=notes&amp;page=2')

    def test_invalid_filters_and_empty_results_are_safe(self):
        response = self.client.get(reverse('home'), {'type': 'unknown', 'page': 'invalid'})
        self.assertEqual(response.context['selected_type'], 'all')
        self.assertEqual(len(response.context['public_posts']), 4)
        response = self.client.get(reverse('home'), {'q': '<script>alert(1)</script>'})
        self.assertContains(response, 'Nothing here just yet')
        self.assertNotContains(response, '<script>alert(1)</script>')
