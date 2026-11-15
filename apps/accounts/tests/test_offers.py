from datetime import timedelta

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Creator
from apps.common.test_support import ProjectTestCase
from apps.content.forms import PostForm
from apps.content.models import Post
from apps.content.services import save_post
from apps.payments.models import MembershipPeriod
from apps.payments.services import grant_membership
from apps.products.models import MembershipTier


class OfferAccessTests(ProjectTestCase):
    def setUp(self):
        super().setUp()
        self.post = Post.objects.create(
            creator=self.creator,
            tier=self.tier,
            title='Members studio',
            body='SECRET PAID BODY',
            public_teaser='A public look at my next painting.',
            media_file=SimpleUploadedFile('secret.pdf', b'%PDF-member-secret'),
        )
        self.public = Post.objects.create(
            creator=self.creator, title='Public sketch', body='Public body'
        )
        self.post_url = reverse('accounts:post_detail', args=[self.creator.slug, self.post.pk])
        self.tier_url = reverse(
            'accounts:membership_detail', args=[self.creator.slug, self.tier.pk]
        )

    def join(self):
        self.signin()
        txn = self.txn(confirmed=True, tier=self.tier)
        grant_membership(txn)
        return txn

    def test_public_locked_metadata_and_membership_listing_only_disclose_public_values(self):
        public = self.client.get(
            reverse('accounts:post_detail', args=[self.creator.slug, self.public.pk])
        )
        self.assertContains(public, 'Public body')
        for url in [self.post_url, self.tier_url]:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, self.post.public_teaser)
            self.assertNotContains(response, 'SECRET PAID BODY')
            self.assertNotContains(response, self.post.media_file.name)
            self.assertIn('no-store', response['Cache-Control'])
        self.assertEqual(self.client.get(self.post.media_file.url).status_code, 404)
        self.assertContains(self.client.get(self.tier_url), 'no automatic charges')

    def test_only_matching_current_members_and_owner_see_content(self):
        self.client.force_login(self.user)
        self.assertContains(self.client.get(self.post_url), 'SECRET PAID BODY')
        self.client.logout()
        self.signin()
        other_tier = MembershipTier.objects.create(
            creator=self.creator, title='Higher', price_in_paise=19900
        )
        other_txn = self.txn(confirmed=True, tier=other_tier)
        grant_membership(other_txn)
        self.assertNotContains(self.client.get(self.post_url), 'SECRET PAID BODY')
        self.join()
        self.assertContains(self.client.get(self.post_url), 'SECRET PAID BODY')
        response = self.client.get(self.post.media_file.url)
        self.assertEqual(response.status_code, 200)
        b''.join(response.streaming_content)
        self.assertContains(self.client.get(self.tier_url), 'Your membership is active')

    def test_expired_refunded_disputed_revoked_and_future_periods_never_grant_content(self):
        txn = self.join()
        for state in ['expired', 'refunded', 'disputed', 'revoked', 'future']:
            txn.status = 'successful'
            txn.save(update_fields=['status'])
            MembershipPeriod.objects.filter(transaction=txn).update(
                starts_at=timezone.now() - timedelta(days=1),
                expires_at=timezone.now() + timedelta(days=29),
                revoked_at=None,
            )
            if state == 'expired':
                MembershipPeriod.objects.filter(transaction=txn).update(
                    expires_at=timezone.now() - timedelta(seconds=1)
                )
            elif state in {'refunded', 'disputed'}:
                txn.status = state
                txn.save(update_fields=['status'])
            elif state == 'revoked':
                MembershipPeriod.objects.filter(transaction=txn).update(revoked_at=timezone.now())
            else:
                MembershipPeriod.objects.filter(transaction=txn).update(
                    starts_at=timezone.now() + timedelta(days=1)
                )
            with self.subTest(state=state):
                self.assertNotContains(self.client.get(self.post_url), 'SECRET PAID BODY')
                self.assertEqual(self.client.get(self.post.media_file.url).status_code, 404)

    def test_wrong_creator_post_target_and_inactive_offers_are_rejected(self):
        other = Creator.objects.create(user=User.objects.create_user('other'), slug='other')
        self.assertEqual(
            self.client.get(
                reverse('accounts:post_detail', args=[other.slug, self.post.pk])
            ).status_code,
            404,
        )
        self.assertEqual(self.client.get(self.tier_url, {'post': self.public.pk}).status_code, 404)
        self.assertEqual(self.client.get(self.tier_url, {'post': 'invalid'}).status_code, 404)
        self.tier.is_active = False
        self.tier.save()
        self.assertEqual(self.client.get(self.tier_url).status_code, 404)
        self.join()
        self.assertEqual(self.client.get(self.tier_url).status_code, 200)
        self.assertContains(self.client.get(self.tier_url), 'no longer available to join')

    def test_closed_creator_retains_current_paid_archive_but_no_public_or_new_buyer_access(self):
        self.join()
        self.user.is_active = False
        self.user.save()
        self.creator.closed_at = timezone.now()
        self.creator.save()
        self.assertContains(self.client.get(self.post_url), 'SECRET PAID BODY')
        self.assertContains(self.client.get(self.tier_url), 'no longer available to join')
        public_url = reverse('accounts:post_detail', args=[self.creator.slug, self.public.pk])
        self.assertEqual(self.client.get(public_url).status_code, 404)
        self.assertEqual(Client().get(self.post_url).status_code, 404)
        outsider = Client()
        self.signin('outsider@example.test', outsider)
        self.assertEqual(outsider.get(self.post_url).status_code, 404)

    def test_checkout_persists_safe_target_and_purchase_recovery_returns_to_post(self):
        self.signin()
        self.tier.price_in_paise = 0
        self.tier.save()
        response = self.client.post(
            reverse('payments:initiate_checkout'),
            {'tier_id': self.tier.pk, 'return_post_id': self.post.pk},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['access_url'], self.post_url)
        self.assertContains(self.client.get(response.json()['status_url']), 'Return to your post')
        from apps.payments.models import Transaction

        txn = Transaction.objects.get(pk=response.json()['transaction_id'])
        self.assertEqual(txn.return_post_id, self.post.pk)
        before = Transaction.objects.count()
        bad = self.client.post(
            reverse('payments:initiate_checkout'),
            {'tier_id': self.tier.pk, 'return_post_id': self.public.pk},
        )
        self.assertEqual(bad.status_code, 404)
        self.assertEqual(Transaction.objects.count(), before)

    def test_creator_can_publish_and_edit_public_preview_separately(self):
        form = PostForm(
            {
                'title': 'New',
                'body': 'Protected body',
                'public_teaser': 'Public preview',
                'tier': self.tier.pk,
            },
            creator=self.creator,
        )
        self.assertTrue(form.is_valid(), form.errors)
        post = save_post(self.creator, **form.cleaned_data)
        self.assertEqual(post.public_teaser, 'Public preview')
        form = PostForm(
            {
                'title': 'New',
                'body': 'Protected body',
                'public_teaser': 'x' * 1001,
                'tier': self.tier.pk,
            },
            creator=self.creator,
        )
        self.assertFalse(form.is_valid())
        self.client.force_login(self.user)
        self.assertContains(
            self.client.get(reverse('content:post_edit', args=[post.pk])), 'Public preview'
        )

    def test_archive_is_paginated_and_does_not_render_protected_text(self):
        Post.objects.bulk_create(
            [
                Post(
                    creator=self.creator,
                    tier=self.tier,
                    title=f'Archive {i}',
                    body='UNIQUE ARCHIVE SECRET',
                )
                for i in range(30)
            ]
        )
        first = self.client.get(self.tier_url, {'post': self.post.pk})
        second = self.client.get(self.tier_url, {'post': self.post.pk, 'page': 2})
        self.assertEqual(len(first.context['posts']), 24)
        self.assertEqual(len(second.context['posts']), 7)
        self.assertNotContains(first, 'UNIQUE ARCHIVE SECRET')
        self.assertContains(first, f'post={self.post.pk}&amp;page=2')
