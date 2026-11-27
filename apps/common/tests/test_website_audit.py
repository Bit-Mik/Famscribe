from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.chat.models import ChatThread
from apps.common.test_support import ProjectTestCase
from apps.content.models import Post
from apps.payments.services import grant_membership


class WebsiteAuditTests(ProjectTestCase):
    def image(self, name):
        buffer = BytesIO()
        Image.new('RGB', (8, 8), 'purple').save(buffer, 'PNG')
        return SimpleUploadedFile(name, buffer.getvalue(), content_type='image/png')

    def test_suspension_hides_direct_public_content_but_retains_purchase_access(self):
        post = Post.objects.create(
            creator=self.creator,
            title='Public post',
            body='Hidden during suspension',
            media_file=self.image('public.png'),
        )
        free = type(self.product).objects.create(
            creator=self.creator,
            title='Free download',
            price_in_paise=0,
            digital_file=SimpleUploadedFile('free.pdf', b'%PDF-1.7 free'),
        )
        self.creator.suspended_at = timezone.now()
        self.creator.save()
        for url in [
            reverse('accounts:post_detail', args=[self.creator.slug, post.pk]),
            post.media_file.url,
            free.digital_file.url,
            reverse('products:download_product', args=[free.pk]),
        ]:
            with self.subTest(url=url):
                self.assertIn(Client().get(url).status_code, (403, 404))
        self.txn(confirmed=True, product=self.product)
        self.signin()
        response = self.client.get(self.product.digital_file.url)
        self.assertEqual(response.status_code, 200)
        b''.join(response.streaming_content)
        self.client.force_login(self.user)
        self.assertContains(
            self.client.get(reverse('accounts:post_detail', args=[self.creator.slug, post.pk])),
            'Hidden during suspension',
        )

    def test_unavailable_creator_images_are_private_and_owner_profiles_remain_readable(self):
        self.creator.profile_picture.save('avatar.png', self.image('avatar.png'))
        self.creator.banner_image.save('banner.png', self.image('banner.png'))
        self.tier.cover_image.save('tier.png', self.image('tier.png'))
        self.product.cover_image.save('product.png', self.image('product.png'))
        self.client.force_login(self.user)
        for state in ('suspended_at', 'closed_at'):
            setattr(self.creator, state, timezone.now())
            self.creator.save()
            for url in (
                reverse('accounts:creator_profile', args=[self.creator.slug]),
                reverse('chat:buyer_chat', args=[self.creator.slug]),
                self.creator.profile_picture.url,
                self.creator.banner_image.url,
                self.tier.cover_image.url,
                self.product.cover_image.url,
            ):
                with self.subTest(state=state, url=url):
                    self.assertEqual(Client().get(url).status_code, 404)
            for url in (
                self.creator.profile_picture.url,
                self.creator.banner_image.url,
                self.tier.cover_image.url,
                self.product.cover_image.url,
            ):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertIn('no-store', response['Cache-Control'])
                b''.join(response.streaming_content)
            setattr(self.creator, state, None)
            self.creator.save()

    def test_private_html_and_conversations_are_not_cacheable(self):
        self.client.force_login(self.user)
        self.signin()
        thread = ChatThread.objects.create(creator=self.creator, buyer_email=self.email)
        paths = [
            reverse('analytics:dashboard_root'),
            reverse('accounts:settings_dashboard'),
            reverse('accounts:creator_profile', args=[self.creator.slug]),
            reverse('accounts:buyer_settings'),
            reverse('chat:inbox'),
            reverse('chat:buyer_chat', args=[self.creator.slug]),
            reverse('chat:thread_fragment', args=[thread.pk]),
        ]
        for url in paths:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertIn('no-store', response.get('Cache-Control', ''))

    def test_personalized_public_pages_and_account_json_are_not_cacheable(self):
        self.assertNotIn('no-store', Client().get('/').get('Cache-Control', ''))
        self.signin()
        response = self.client.get('/')
        self.assertIn('private', response['Cache-Control'])
        self.assertIn('no-store', response['Cache-Control'])
        self.client.force_login(self.user)
        response = self.client.get(reverse('accounts:check_slug'), {'slug': 'available-page'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('no-store', response['Cache-Control'])

    def test_owners_can_read_archived_listing_covers_without_making_them_public(self):
        self.tier.cover_image.save('tier-cover.png', self.image('tier.png'))
        self.product.cover_image.save('product-cover.png', self.image('product.png'))
        self.tier.is_active = False
        self.tier.save()
        self.product.is_active = False
        self.product.save()
        self.client.force_login(self.user)
        for url in [self.tier.cover_image.url, self.product.cover_image.url]:
            with self.subTest(url=url):
                self.assertEqual(Client().get(url).status_code, 404)
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertIn('no-store', response['Cache-Control'])
                b''.join(response.streaming_content)

    @override_settings(WALLET_ENABLED=True)
    def test_pricing_explains_optional_wallet_renewal(self):
        response = self.client.get('/pricing/')
        self.assertContains(response, 'optional wallet auto-renew')
        self.assertNotContains(response, 'with no automatic renewal')

    def test_free_members_are_not_labelled_as_paying_subscribers(self):
        self.tier.price_in_paise = 0
        self.tier.save()
        grant_membership(self.txn(amount=0, confirmed=True, tier=self.tier))
        self.client.force_login(self.user)
        response = self.client.get(reverse('analytics:analytics'))
        self.assertContains(response, 'Active Members')
        self.assertNotContains(response, 'Paid Members')
        self.assertNotContains(response, 'Recurring subscribers')
        self.assertNotContains(
            self.client.get(reverse('analytics:audience')), 'Paying in last 30 days'
        )
