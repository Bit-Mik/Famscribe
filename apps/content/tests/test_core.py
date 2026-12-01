import json
import shutil
import subprocess
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db.models.deletion import ProtectedError
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.common.test_support import ProjectTestCase
from apps.content.models import Post, PostVideoJob
from apps.content.services import can_buyer_view_post
from apps.content.video_jobs import process_next_video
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

    def test_admin_video_upload_queues_an_unpublished_post(self):
        self.user.is_staff = self.user.is_superuser = True
        self.user.save(update_fields=['is_staff', 'is_superuser'])
        self.client.force_login(self.user)
        with patch('apps.content.media.subprocess.run', side_effect=AssertionError('web encoding')):
            response = self.client.post(
                reverse('admin:content_post_add'),
                {
                    'creator': self.creator.pk,
                    'tier': self.tier.pk,
                    'title': 'Admin video',
                    'body': 'Queued by staff.',
                    'media_file': SimpleUploadedFile(
                        'admin.mp4', b'\x00\x00\x00\x18ftypisom\x00\x00\x00\x00isommp42'
                    ),
                    '_save': 'Save',
                },
            )
        self.assertEqual(response.status_code, 302)
        post = Post.objects.get(title='Admin video')
        self.assertFalse(post.is_published)
        self.assertEqual(post.video_job.status, PostVideoJob.Status.QUEUED)

    @skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg is required')
    def test_post_video_is_smaller_and_served_privately_as_mp4(self):
        with TemporaryDirectory() as folder:
            source = Path(folder) / 'original.mov'
            subprocess.run(
                [
                    'ffmpeg',
                    '-v',
                    'error',
                    '-f',
                    'lavfi',
                    '-i',
                    'testsrc2=size=1440x808:rate=24',
                    '-f',
                    'lavfi',
                    '-i',
                    'sine=frequency=440',
                    '-t',
                    '1',
                    '-c:v',
                    'libx264',
                    '-preset',
                    'ultrafast',
                    '-crf',
                    '0',
                    '-threads',
                    '1',
                    '-c:a',
                    'aac',
                    str(source),
                ],
                check=True,
                timeout=20,
                capture_output=True,
            )
            original = source.read_bytes()
            self.client.force_login(self.user)
            with patch(
                'apps.content.media.subprocess.run', side_effect=AssertionError('web encoding')
            ):
                response = self.client.post(
                    reverse('content:post_list'),
                    {
                        'title': 'Optimized video',
                        'body': 'Members only',
                        'tier': self.tier.pk,
                        'media_file': SimpleUploadedFile('original.mov', original),
                    },
                )
            self.assertEqual(response.status_code, 302)
            post = Post.objects.get(title='Optimized video')
            source_name = post.video_job.source.name
            upload_storage = post.video_job.source.storage
            self.assertFalse(post.is_published)
            self.assertContains(self.client.get(response.url), 'Video queued')
            self.assertEqual(self.client.get(upload_storage.url(source_name)).status_code, 404)
            self.assertEqual(
                self.client.get(
                    reverse('accounts:post_detail', args=[self.creator.slug, post.pk])
                ).status_code,
                404,
            )
            call_command('process_post_videos')
            post.refresh_from_db()
            self.assertTrue(post.is_published)
            self.assertFalse(upload_storage.exists(source_name))
            self.assertEqual(post.media_type, 'video/mp4')
            response = self.client.get(post.media_file.url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response['Content-Type'], 'video/mp4')
            self.assertEqual(response['Cache-Control'], 'private, no-store')
            compressed = b''.join(response.streaming_content)
            self.assertLess(len(compressed), len(original))
            target = Path(folder) / 'compressed.mp4'
            target.write_bytes(compressed)
            probe = subprocess.run(
                [
                    'ffprobe',
                    '-v',
                    'error',
                    '-show_entries',
                    'stream=codec_name,width,height:format=duration',
                    '-of',
                    'json',
                    str(target),
                ],
                check=True,
                timeout=5,
                capture_output=True,
            )
            metadata = json.loads(probe.stdout)
            video, audio = metadata['streams']
            self.assertEqual(video['codec_name'], 'h264')
            self.assertEqual(audio['codec_name'], 'aac')
            self.assertLessEqual(max(video['width'], video['height']), 1280)
            self.assertAlmostEqual(float(metadata['format']['duration']), 1, delta=0.1)
            self.assertEqual(Client().get(post.media_file.url).status_code, 404)
            self.assertEqual(
                Client().get(post.video_poster.url, HTTP_RANGE='bytes=0-5').status_code, 404
            )
            poster = self.client.get(post.video_poster.url)
            self.assertEqual(poster['Content-Type'], 'image/webp')
            self.assertEqual(poster['Cache-Control'], 'private, no-store')
            with post.video_poster.open('rb') as file, Image.open(file) as image:
                self.assertLessEqual(image.width, 480)
                self.assertLessEqual(image.height, 270)
            partial = self.client.get(post.media_file.url, HTTP_RANGE='bytes=7-31')
            self.assertEqual(partial.status_code, 206)
            self.assertEqual(partial['Content-Range'], f'bytes 7-31/{len(compressed)}')
            self.assertEqual(b''.join(partial.streaming_content), compressed[7:32])

    @skipUnless(shutil.which('ffprobe'), 'FFprobe is required')
    def test_signature_only_video_is_rejected_without_publishing_a_post(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse('content:post_list'),
            {
                'title': 'Invalid video',
                'body': 'Draft',
                'media_file': SimpleUploadedFile(
                    'invalid.mp4', b'\x00\x00\x00\x18ftypisom\x00\x00\x00\x00isommp42'
                ),
            },
        )
        self.assertEqual(response.status_code, 302)
        call_command('process_post_videos')
        draft = Post.objects.get(title='Invalid video')
        self.assertFalse(draft.is_published)
        self.assertEqual(draft.video_job.status, PostVideoJob.Status.FAILED)
        self.assertFalse(draft.video_job.source)
        self.assertContains(self.client.get(response.url), 'The video could not be processed.')
        self.assertNotContains(
            Client().get(reverse('accounts:creator_profile', args=[self.creator.slug])),
            'Invalid video',
        )

    def test_replacement_keeps_the_current_post_visible_and_retries_temporary_failures(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse('content:post_edit', args=[self.post.pk]),
            {
                'title': 'Replacement video',
                'body': 'Revised copy',
                'tier': self.tier.pk,
                'media_file': SimpleUploadedFile(
                    'replacement.mp4', b'\x00\x00\x00\x18ftypisom\x00\x00\x00\x00isommp42'
                ),
            },
        )
        self.assertEqual(response.status_code, 302)
        self.post.refresh_from_db()
        self.assertEqual(self.post.title, 'Private post')
        self.assertTrue(self.post.is_published)
        job = self.post.video_job
        source_name = job.source.name
        with (
            patch('apps.content.video_jobs.process_video', side_effect=OSError('temporary')),
            self.assertLogs('apps.content.video_jobs', level='ERROR'),
        ):
            self.assertTrue(process_next_video())
        job.refresh_from_db()
        self.assertEqual(job.attempts, 1)
        self.assertEqual(job.status, PostVideoJob.Status.QUEUED)
        self.assertTrue(job.source.storage.exists(source_name))
        self.assertFalse(process_next_video())
        PostVideoJob.objects.filter(pk=job.pk).update(available_at=timezone.now())
        with patch(
            'apps.content.video_jobs.process_video', side_effect=lambda source, _: (source, None)
        ):
            call_command('process_post_videos')
        self.post.refresh_from_db()
        self.assertEqual(self.post.title, 'Replacement video')
        self.assertEqual(self.post.media_file.name, source_name)
        self.assertTrue(job.source.storage.exists(source_name))
        self.assertFalse(PostVideoJob.objects.filter(pk=job.pk).exists())

    def test_edit_form_retains_archived_gate(self):
        from apps.content.forms import PostForm

        archive_listing(self.tier)
        form = PostForm(instance=self.post, creator=self.creator)
        self.assertIn(self.tier, list(form.fields['tier'].queryset))

    def test_rejected_post_creation_keeps_draft_and_open_form(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse('content:post_list'),
            {
                'title': 'Draft title',
                'body': 'Keep this body',
                'tier': self.tier.pk,
                'media_file': SimpleUploadedFile('bad.pdf', b'not a PDF'),
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'value="Draft title"')
        self.assertContains(response, '>Keep this body</textarea>')
        self.assertContains(response, f'value="{self.tier.pk}" selected')
        backdrop = next(
            line
            for line in response.content.decode().splitlines()
            if 'id="post-modal-backdrop"' in line
        )
        self.assertNotIn('hidden', backdrop)
        self.assertFalse(Post.objects.filter(title='Draft title').exists())

    def test_rejected_post_edit_keeps_empty_draft_and_submitted_public_gate(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse('content:post_edit', args=[self.post.pk]),
            {'title': '', 'body': '', 'tier': ''},
        )
        self.assertContains(response, 'name="title" value=""')
        self.assertNotContains(response, self.post.body)
        self.assertContains(response, 'value="" selected')
        self.post.refresh_from_db()
        self.assertEqual(self.post.title, 'Private post')
        self.assertEqual(self.post.tier_id, self.tier.pk)

    def test_creator_pdf_previews_are_attachment_links(self):
        self.post.media_file = SimpleUploadedFile('document.pdf', b'%PDF-1.7\ncontent')
        self.post.save()
        self.client.force_login(self.user)
        for name, args in [('content:post_list', []), ('content:post_edit', [self.post.pk])]:
            with self.subTest(page=name):
                response = self.client.get(reverse(name, args=args))
                self.assertContains(response, f'href="{self.post.media_file.url}"')
                self.assertNotContains(response, f'<img src="{self.post.media_file.url}"')
