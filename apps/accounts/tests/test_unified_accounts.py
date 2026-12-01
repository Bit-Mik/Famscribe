from uuid import uuid4

from django.contrib.auth.models import User
from django.db import IntegrityError
from django.test import Client, override_settings
from django.urls import reverse

from apps.accounts.models import BuyerIdentity, Creator
from apps.accounts.page_addresses import RESERVED_SLUGS, is_slug_available, suggest_page_address
from apps.accounts.services import generate_magic_link_token
from apps.accounts.services.creator_setup import create_creator_profile
from apps.accounts.views.setup import CreatorSetupForm
from apps.common.test_support import ProjectTestCase
from apps.payments import wallet


class UnifiedAccountTests(ProjectTestCase):
    details = {
        'name': 'Member Artist',
        'page_address': 'member-artist',
        'bio': 'I paint and share my process.',
        'publish_as_creator': 'on',
    }

    def verified_login(self, email=None):
        return self.client.get(
            reverse('accounts:verify_magic_link'),
            {'token': generate_magic_link_token(email or self.email)},
        )

    def test_guest_has_one_signin_legacy_links_converge_and_admin_is_hidden(self):
        page = self.client.get(reverse('home'))
        self.assertContains(page, '>Sign in</a>', count=1)
        for label in ['Member sign-in', 'Creator sign-in', 'Admin workspace', '/admin/']:
            self.assertNotContains(page, label)
        for alias in [
            'accounts:creator_login',
            'accounts:creator_email',
            'accounts:creator_email_signup',
        ]:
            self.assertEqual(self.client.get(reverse(alias)).status_code, 302)
            self.assertContains(
                self.client.get(reverse(alias), follow=True), 'Sign in to Famscribe'
            )
        self.assertEqual(self.client.get(reverse('admin:index')).status_code, 302)

    def test_email_defaults_to_member_and_setup_requires_details_and_reuses_same_account(self):
        before = Creator.objects.count()
        self.assertRedirects(self.verified_login(), reverse('accounts:buyer_settings'))
        user = User.objects.get(email=self.email)
        identity_id = self.client.session['buyer_identity_id']
        self.assertEqual(self.client.session['account_view'], 'member')
        self.assertFalse(hasattr(user, 'creator_profile'))
        self.assertContains(self.client.get(reverse('accounts:start_creating')), 'About your work')
        response = self.client.post(reverse('accounts:start_creating'), {'name': 'Partial setup'})
        self.assertContains(response, 'This field is required.')
        self.assertEqual(Creator.objects.count(), before)
        self.assertRedirects(
            self.client.post(
                reverse('accounts:start_creating'),
                {
                    **self.details,
                    'user_id': self.user.pk,
                    'email': self.user.email,
                    'is_staff': 'on',
                    'kyc_status': 'verified',
                },
            ),
            reverse('analytics:dashboard_root'),
        )
        creator = Creator.objects.get(user=user)
        self.assertEqual(creator.kyc_status, 'pending')
        self.assertFalse(user.is_staff)
        from apps.content.models import Post

        Post.objects.create(
            creator=creator, title='My first painting', body='A public studio note.'
        )
        explore = self.client.get(reverse('home'))
        self.assertContains(explore, '@member-artist')
        self.assertNotContains(explore, user.username)
        self.assertEqual(User.objects.filter(email=self.email).count(), 1)
        self.assertEqual(self.client.session['buyer_identity_id'], identity_id)
        self.client.post(reverse('accounts:switch_account_view'), {'view': 'member'})
        self.assertEqual(self.client.session['account_view'], 'member')
        self.client.post(reverse('accounts:start_creating'), self.details)
        self.assertEqual(Creator.objects.filter(user=user).count(), 1)

    @override_settings(IS_DEMO=True, WALLET_ENABLED=True)
    def test_existing_wallet_and_purchases_survive_becoming_creator(self):
        self.verified_login()
        wallet.start_topup(self.email, 50000, uuid4(), demo=True)
        txn = wallet.purchase(self.email, self.creator, uuid4(), product=self.product)[
            'transaction'
        ]
        identity = BuyerIdentity.objects.get(email=self.email)
        self.client.post(reverse('accounts:start_creating'), self.details)
        self.client.post(reverse('accounts:switch_account_view'), {'view': 'member'})
        self.assertContains(
            self.client.get(reverse('accounts:buyer_settings')), str(txn.reference_id)
        )
        self.assertEqual(wallet.wallet_for(self.email).balance_paise, 40100)
        self.assertEqual(self.client.session['buyer_identity_id'], str(identity.pk))

    def test_creator_address_is_prefilled_and_optional_on_submission(self):
        self.verified_login()
        page = self.client.get(reverse('accounts:start_creating'))
        self.assertTrue(
            is_slug_available(page.context['form']['page_address'].value())['available']
        )
        self.assertContains(page, 'change it later in creator settings')
        response = self.client.post(
            reverse('accounts:start_creating'),
            {key: value for key, value in self.details.items() if key != 'page_address'},
        )
        self.assertRedirects(response, reverse('analytics:dashboard_root'))
        self.assertEqual(Creator.objects.get(user__email=self.email).slug, 'member-artist')

    def test_suggestions_handle_duplicates_reserved_non_ascii_and_long_names(self):
        for name in ['artist', 'admin', 'Li', 'चित्रकार', 'A' * 150]:
            with self.subTest(name=name):
                address = suggest_page_address(name)
                self.assertTrue(is_slug_available(address)['available'])
                self.assertTrue(3 <= len(address) <= 50)
                self.assertNotIn(address, RESERVED_SLUGS)
        self.assertEqual(suggest_page_address('Member Artist'), 'member-artist')

    def test_suggestion_endpoint_requires_signin_and_does_not_reserve_an_address(self):
        url = reverse('accounts:page_address_suggestion')
        self.assertEqual(self.client.get(url, {'name': 'Artist'}).status_code, 401)
        self.verified_login()
        before = Creator.objects.count()
        response = self.client.get(url, {'name': 'Member Artist'})
        self.assertEqual(response.json()['address'], 'member-artist')
        self.assertEqual(Creator.objects.count(), before)
        self.assertEqual(self.client.get(url, {'name': 'A' * 151}).status_code, 400)
        self.assertEqual(self.client.post(url, {'name': 'Artist'}).status_code, 405)

    def test_custom_address_is_preserved_and_taken_custom_address_still_errors(self):
        form = CreatorSetupForm(
            {**self.details, 'page_address': 'my-own-studio', 'page_address_mode': 'manual'}
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['page_address'], 'my-own-studio')
        taken = CreatorSetupForm(
            {**self.details, 'page_address': self.creator.slug, 'page_address_mode': 'manual'}
        )
        self.assertFalse(taken.is_valid())
        self.assertIn('page_address', taken.errors)

    def test_automatic_address_recovers_when_claimed_after_validation(self):
        form = CreatorSetupForm({**self.details, 'page_address_mode': 'automatic'})
        self.assertTrue(form.is_valid(), form.errors)
        competitor = User.objects.create_user('address-competitor')
        Creator.objects.create(user=competitor, slug=form.cleaned_data['page_address'])
        target = User.objects.create_user('address-target', email='address-target@example.test')
        user = create_creator_profile(
            target.email,
            name=form.cleaned_data['name'],
            address=form.cleaned_data['page_address'],
            bio=form.cleaned_data['bio'],
            automatic_address=form.automatic_address,
        )
        self.assertEqual(user, target)
        creator = Creator.objects.get(user=target)
        self.assertNotEqual(creator.slug, 'member-artist')
        self.assertTrue(creator.slug.startswith('member-artist-'))
        self.assertEqual(Creator.objects.filter(user=target).count(), 1)
        custom = CreatorSetupForm(
            {**self.details, 'page_address': 'custom-studio', 'page_address_mode': 'manual'}
        )
        self.assertTrue(custom.is_valid(), custom.errors)
        Creator.objects.create(
            user=User.objects.create_user('custom-competitor'), slug='custom-studio'
        )
        with self.assertRaises(IntegrityError):
            create_creator_profile(
                'custom-target@example.test',
                name=custom.cleaned_data['name'],
                address=custom.cleaned_data['page_address'],
                bio=custom.cleaned_data['bio'],
                automatic_address=custom.automatic_address,
            )
        self.assertFalse(User.objects.filter(email='custom-target@example.test').exists())

    def test_password_login_supports_email_defaults_to_member_and_staff_uses_admin_only(self):
        result = self.client.post(
            reverse('accounts:buyer_signin'),
            {'username': self.user.email, 'password': 'StrongDemo!234'},
        )
        self.assertRedirects(result, reverse('accounts:buyer_settings'))
        self.assertEqual(self.client.session['account_view'], 'member')
        self.client.logout()
        admin = User.objects.create_superuser(
            'admin-only', 'admin@example.test', 'Admin password 2026!'
        )
        response = self.client.post(
            reverse('accounts:buyer_signin'),
            {'username': admin.username, 'password': 'Admin password 2026!'},
        )
        self.assertContains(response, 'Please check your sign-in details.')
        self.assertNotIn('_auth_user_id', self.client.session)
        self.client.force_login(admin)
        self.assertNotContains(self.client.get(reverse('home')), '/admin/')
        self.assertContains(self.client.get(reverse('admin:index')), 'Review queues')

    def test_setup_requires_verified_identity_csrf_and_cannot_reopen_blocked_accounts(self):
        self.assertEqual(
            self.client.post(reverse('accounts:start_creating'), self.details).status_code, 302
        )
        self.assertEqual(Creator.objects.count(), 1)
        csrf = Client(enforce_csrf_checks=True)
        csrf.get(
            reverse('accounts:verify_magic_link'), {'token': generate_magic_link_token(self.email)}
        )
        self.assertEqual(
            csrf.post(reverse('accounts:start_creating'), self.details).status_code, 403
        )
        self.user.is_staff = True
        self.user.save()
        self.verified_login(self.user.email)
        response = self.client.post(reverse('accounts:start_creating'), self.details)
        self.assertContains(response, 'This account needs review')
        self.assertEqual(Creator.objects.count(), 1)
