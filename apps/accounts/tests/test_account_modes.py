import time

from django.contrib.auth.models import User
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import BuyerIdentity, Creator
from apps.accounts.services import generate_magic_link_token
from apps.common.test_support import ProjectTestCase


class AccountViewTests(ProjectTestCase):
    def test_staff_without_creator_returns_to_admin_but_cannot_write_creator_content(self):
        operator = User.objects.create_user('site-operator', is_staff=True)
        self.client.force_login(operator)
        session_id = self.client.session['_auth_user_id']
        self.assertRedirects(
            self.client.get(reverse('analytics:dashboard_root')), reverse('admin:index')
        )
        self.assertEqual(self.client.session['_auth_user_id'], session_id)
        self.assertEqual(self.client.post(reverse('content:post_list')).status_code, 403)
        operator.is_staff = False
        operator.save()
        self.assertEqual(self.client.get(reverse('analytics:dashboard_root')).status_code, 403)

    def test_creator_setup_navigation_requires_signin_and_no_existing_creator_profile(self):
        for url in (reverse('home'), reverse('accounts:buyer_signin')):
            self.assertNotContains(self.client.get(url), '>Start creating</a>')
        self.member_login(self.email)
        self.assertContains(self.client.get(reverse('home')), '>Start creating</a>')
        self.client.logout()
        self.password_login()
        self.assertNotContains(self.client.get(reverse('home')), '>Start creating</a>')
        self.creator.signup_pending = True
        self.creator.save()
        self.client.force_login(self.user)
        self.assertNotContains(self.client.get(reverse('home')), '>Start creating</a>')

    def switch(self, view, **extra):
        return self.client.post(reverse('accounts:switch_account_view'), {'view': view, **extra})

    def member_login(self, email):
        token = generate_magic_link_token(email)
        return self.client.get(
            reverse('accounts:verify_magic_link'),
            {'token': token, 'next': reverse('accounts:buyer_settings')},
        )

    def password_login(self):
        return self.client.post(
            reverse('accounts:creator_login'),
            {'username': self.user.username, 'password': 'StrongDemo!234'},
        )

    def test_password_creator_switches_to_own_purchases_and_back_without_changing_roles(self):
        own = self.txn(confirmed=True, product=self.product, buyer_email=self.user.email)
        other = self.txn(confirmed=True, tier=self.tier)
        self.password_login()
        self.assertEqual(self.client.session['account_view'], 'member')
        self.assertRedirects(
            self.switch('member', email=self.email, next='https://invalid.example/'),
            reverse('home'),
        )
        self.assertEqual(int(self.client.session['_auth_user_id']), self.user.pk)
        identity = BuyerIdentity.objects.get(pk=self.client.session['buyer_identity_id'])
        self.assertEqual(identity.email, self.user.email)
        page = self.client.get(reverse('accounts:buyer_settings'))
        self.assertContains(page, str(own.reference_id))
        self.assertNotContains(page, str(other.reference_id))
        self.assertNotContains(page, 'Finance &amp; Growth')
        self.assertContains(page, 'My library')
        self.assertRedirects(self.switch('creator'), reverse('analytics:dashboard_root'))
        self.assertEqual(self.client.session['account_view'], 'creator')
        self.assertEqual(Creator.objects.count(), 1)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_staff)

    def test_switch_is_post_only_csrf_protected_and_accepts_only_known_views(self):
        self.assertEqual(self.client.get(reverse('accounts:switch_account_view')).status_code, 405)
        self.assertEqual(
            Client(enforce_csrf_checks=True)
            .post(reverse('accounts:switch_account_view'), {'view': 'member'})
            .status_code,
            403,
        )
        self.assertEqual(self.switch('admin').status_code, 400)
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertRedirects(self.switch('member'), reverse('home'))

    def test_ordinary_member_has_consumer_navigation_and_cannot_gain_creator_access(self):
        self.member_login(self.email)
        member = User.objects.get(pk=self.client.session['_auth_user_id'])
        self.assertEqual(member.email, self.email)
        self.assertFalse(hasattr(member, 'creator_profile'))
        self.assertEqual(self.client.session['account_view'], 'member')
        page = self.client.get(reverse('accounts:buyer_settings'))
        for label in [
            'My library',
            'My memberships',
            'My digital products',
            'Payment history',
            'Start creating',
        ]:
            self.assertContains(page, label)
        self.assertNotContains(page, 'data-account-switcher')
        self.assertNotContains(page, 'Finance &amp; Growth')
        self.assertEqual(
            self.switch('creator', user_id=self.user.pk, email=self.user.email).status_code, 403
        )
        self.assertEqual(Creator.objects.count(), 1)

    def test_member_email_proof_can_explicitly_open_its_existing_creator_account(self):
        self.member_login(self.user.email)
        self.assertEqual(int(self.client.session['_auth_user_id']), self.user.pk)
        self.assertContains(
            self.client.get(reverse('accounts:buyer_settings')), 'data-account-switcher'
        )
        self.assertRedirects(self.switch('creator'), reverse('analytics:dashboard_root'))
        self.assertEqual(int(self.client.session['_auth_user_id']), self.user.pk)
        self.assertRedirects(self.switch('member'), reverse('home'))

    def test_email_only_switch_cannot_open_ambiguous_staff_inactive_or_closed_creators(self):
        for blocked in ['duplicate', 'staff', 'inactive', 'closed', 'pending']:
            self.client.logout()
            self.user.is_staff = blocked == 'staff'
            self.user.is_active = blocked != 'inactive'
            self.user.save()
            self.creator.closed_at = timezone.now() if blocked == 'closed' else None
            self.creator.signup_pending = blocked == 'pending'
            self.creator.save()
            duplicate = (
                User.objects.create_user('duplicate', self.user.email)
                if blocked == 'duplicate'
                else None
            )
            self.member_login(self.user.email)
            self.assertEqual(self.switch('creator').status_code, 403, blocked)
            self.assertNotIn('_auth_user_id', self.client.session)
            if duplicate:
                duplicate.delete()

    def test_unverified_legacy_email_cannot_switch_into_either_account(self):
        session = self.client.session
        session['buyer_email'] = self.user.email
        session.save()
        self.assertEqual(self.switch('creator').status_code, 403)
        response = self.switch('member')
        self.assertRedirects(response, reverse('home'))
        self.assertIn(
            reverse('accounts:buyer_signin'),
            self.client.get(reverse('accounts:buyer_settings')).url,
        )
        self.assertNotIn('buyer_identity_id', self.client.session)

    def test_ambiguous_creator_email_requires_member_email_proof(self):
        User.objects.create_user('duplicate', self.user.email)
        self.password_login()
        self.assertRedirects(self.switch('member'), reverse('home'))
        self.assertIn(
            reverse('accounts:buyer_signin'),
            self.client.get(reverse('accounts:buyer_settings')).url,
        )
        self.assertNotIn('buyer_identity_id', self.client.session)
        self.member_login(self.user.email)
        self.assertRedirects(self.switch('member'), reverse('home'))

    def test_switch_does_not_turn_old_member_authentication_into_recent_sensitive_authentication(
        self,
    ):
        self.user.set_unusable_password()
        self.user.save()
        self.member_login(self.user.email)
        old = time.time() - 601
        session = self.client.session
        session['member_authenticated_at'] = old
        session['creator_authenticated_at'] = old
        session.save()
        self.switch('creator')
        self.assertEqual(self.client.session['creator_authenticated_at'], old)
        self.client.post(reverse('accounts:deactivate_creator'), {'confirm_email': self.user.email})
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)

    def test_member_and_creator_logout_clear_both_identities_and_the_view_preference(self):
        for logout_view in ['accounts:buyer_logout', 'accounts:creator_logout']:
            self.password_login()
            self.switch('member')
            self.client.post(reverse(logout_view))
            for key in [
                '_auth_user_id',
                'buyer_identity_id',
                'account_view',
                'member_authenticated_at',
                'creator_authenticated_at',
            ]:
                self.assertNotIn(key, self.client.session)

    def test_mode_persists_on_public_pages_while_direct_dashboard_pages_show_their_own_navigation(
        self,
    ):
        self.password_login()
        self.switch('member')
        for _ in range(2):
            page = self.client.get(reverse('home'))
            self.assertEqual(page.context['account_view'], 'member')
            self.assertNotContains(page, 'Finance &amp; Growth')
        self.assertEqual(
            self.client.get(reverse('content:post_list')).context['account_view'], 'creator'
        )
        self.assertEqual(
            self.client.get(reverse('accounts:buyer_settings')).context['account_view'], 'member'
        )

    def test_new_creator_login_does_not_reuse_another_members_identity(self):
        self.member_login(self.email)
        self.password_login()
        self.assertEqual(
            BuyerIdentity.objects.get(pk=self.client.session['buyer_identity_id']).email,
            self.user.email,
        )
        self.switch('member')
        self.assertEqual(
            BuyerIdentity.objects.get(pk=self.client.session['buyer_identity_id']).email,
            self.user.email,
        )
