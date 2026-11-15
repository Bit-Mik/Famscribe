from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models.deletion import ProtectedError
from django.urls import reverse
from django.utils import timezone

from apps.common.test_support import ProjectTestCase
from apps.content.models import Post
from apps.content.services import can_buyer_view_post
from apps.payments.services import process_successful_payment
from apps.products.services import archive_listing


class ContentTests(ProjectTestCase):
    def setUp(self):
        super().setUp()
        self.post = Post.objects.create(
            creator=self.creator,
            tier=self.tier,
            title='Private post',
            body='SECRET PRIVATE BODY',
            media_file=SimpleUploadedFile('secret.txt', b'PRIVATE MEDIA'),
        )

    def test_locked_profile_does_not_include_body_or_private_media(self):
        response = self.client.get(reverse('accounts:creator_profile', args=[self.creator.slug]))
        self.assertNotContains(response, self.post.body)
        self.assertNotContains(response, self.post.media_file.url)
        self.assertEqual(self.client.get(self.post.media_file.url).status_code, 404)

    def test_owner_can_view_gated_posts(self):
        self.client.force_login(self.user)
        self.assertContains(
            self.client.get(reverse('accounts:creator_profile', args=[self.creator.slug])),
            self.post.body,
        )
        response = self.client.get(self.post.media_file.url)
        self.assertEqual(response.status_code, 200)
        b''.join(response.streaming_content)

    def test_archive_does_not_publish_private_posts(self):
        archive_listing(self.tier)
        self.post.refresh_from_db()
        self.assertEqual(self.post.tier_id, self.tier.pk)
        self.assertNotContains(
            self.client.get(reverse('accounts:creator_profile', args=[self.creator.slug])),
            self.post.body,
        )
        with self.assertRaises(ProtectedError):
            self.tier.delete()

    def test_expired_membership_revokes_post_and_media_access(self):
        txn = self.txn(gateway_transaction_id='order_post', tier=self.tier)
        process_successful_payment(txn.gateway_transaction_id, self.payment(txn))
        self.signin()
        self.assertContains(
            self.client.get(reverse('accounts:creator_profile', args=[self.creator.slug])),
            self.post.body,
        )
        txn.membership_period.expires_at = timezone.now() - timedelta(seconds=1)
        txn.membership_period.save()
        self.assertFalse(can_buyer_view_post(self.email, self.post))
        self.assertEqual(self.client.get(self.post.media_file.url).status_code, 404)

    def test_cancellation_only_ends_verified_buyers_membership(self):
        txn = self.txn(gateway_transaction_id='order_cancel', tier=self.tier)
        process_successful_payment(txn.gateway_transaction_id, self.payment(txn))
        self.signin('other@example.com')
        self.client.post(reverse('accounts:cancel_membership', args=[self.tier.pk]))
        self.assertTrue(can_buyer_view_post(self.email, self.post))
        self.signin()
        self.client.post(reverse('accounts:cancel_membership', args=[self.tier.pk]))
        self.assertFalse(can_buyer_view_post(self.email, self.post))

    def test_video_mime_uses_filename_not_signed_url(self):
        self.post.media_file.name = 'private/clip.webm'
        self.assertEqual(self.post.media_type, 'video/webm')
        self.assertFalse(self.post.media_is_image)

    def test_edit_form_retains_archived_gate(self):
        from apps.content.forms import PostForm

        archive_listing(self.tier)
        form = PostForm(instance=self.post, creator=self.creator)
        self.assertIn(self.tier, list(form.fields['tier'].queryset))
