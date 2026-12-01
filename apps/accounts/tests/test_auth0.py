import json
import time
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlencode, urlsplit

import jwt
import requests
from cryptography.hazmat.primitives.asymmetric import rsa
from django.contrib.auth.models import User
from django.core import mail
from django.core.exceptions import ValidationError
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.authentication import auth0 as auth0_auth
from apps.accounts.models import Auth0Identity, BuyerIdentity, Creator
from apps.accounts.services import generate_magic_link_token
from apps.common.test_support import ProjectTestCase


@override_settings(
    AUTH0_DOMAIN='fixture.auth0.com',
    AUTH0_CLIENT_ID='fixture-client',
    AUTH0_CLIENT_SECRET='fixture-secret',
)
class Auth0Tests(ProjectTestCase):
    def start(self, **params):
        response = self.client.post(reverse('accounts:auth0_start'), params)
        self.flow = self.client.session['auth0_oauth']
        return response

    def callback(self, email='new@example.test', subject='auth0|new', **query):
        with patch(
            'apps.accounts.authentication.auth0.exchange_code',
            return_value={'issuer': auth0_auth.issuer(), 'subject': subject, 'email': email},
        ):
            return self.client.get(
                reverse('accounts:auth0_callback'),
                {'code': 'fixture', 'state': self.flow['state'], **query},
            )

    @override_settings(PUBLIC_BASE_URL='https://staging.famscribe.in')
    def test_start_has_csrf_pkce_nonce_fixed_callback_and_safe_return(self):
        self.assertEqual(self.client.get(reverse('accounts:auth0_start')).status_code, 405)
        self.assertEqual(
            Client(enforce_csrf_checks=True).post(reverse('accounts:auth0_start')).status_code, 403
        )
        response = self.start(
            connection='google', next='https://evil.example/', intent='creator', is_staff='on'
        )
        query = parse_qs(urlsplit(response.url).query)
        self.assertEqual(urlsplit(response.url).netloc, 'fixture.auth0.com')
        self.assertEqual(query['connection'], ['google-oauth2'])
        self.assertEqual(query['scope'], ['openid email profile'])
        self.assertEqual(query['code_challenge_method'], ['S256'])
        self.assertEqual(query['nonce'], [self.flow['nonce']])
        self.assertEqual(query['prompt'], ['login'])
        self.assertEqual(self.flow['next'], reverse('accounts:buyer_settings'))
        callback = 'https://staging.famscribe.in/creator/auth/auth0/callback/'
        self.assertEqual(query['redirect_uri'], [callback])
        self.assertEqual(self.flow['callback'], callback)
        self.assertNotIn('client_secret', query)

    def test_bad_expired_denied_and_replayed_callbacks_do_not_exchange(self):
        for kind in ['bad', 'expired', 'denied']:
            self.start()
            if kind == 'expired':
                session = self.client.session
                session['auth0_oauth'] = {**self.flow, 'created': time.time() - 601}
                session.save()
            query = {'state': 'wrong' if kind == 'bad' else self.flow['state'], 'code': 'fixture'}
            if kind == 'denied':
                query['error'] = 'access_denied'
            with patch('apps.accounts.authentication.auth0.exchange_code') as exchange:
                self.client.get(reverse('accounts:auth0_callback'), query)
                exchange.assert_not_called()
            self.assertNotIn('auth0_oauth', self.client.session)
        self.start()
        self.callback()
        with patch('apps.accounts.authentication.auth0.exchange_code') as exchange:
            self.client.get(
                reverse('accounts:auth0_callback'), {'state': self.flow['state'], 'code': 'fixture'}
            )
            exchange.assert_not_called()

    def test_new_user_enters_member_view_and_can_become_creator_without_email(self):
        self.start()
        self.assertRedirects(self.callback(), reverse('accounts:buyer_settings'))
        user = User.objects.get(email='new@example.test')
        self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)
        self.assertEqual(self.client.session['account_view'], 'member')
        self.assertFalse(user.has_usable_password())
        self.assertFalse(user.is_staff)
        self.assertFalse(Creator.objects.filter(user=user).exists())
        self.assertEqual(len(mail.outbox), 0)
        self.assertNotIn('auth0_oauth', self.client.session)
        self.assertNotIn('id_token', self.client.session)
        self.client.post(
            reverse('accounts:start_creating'),
            {
                'name': 'Artist',
                'page_address': 'auth0-artist',
                'bio': 'My paintings.',
                'publish_as_creator': 'on',
            },
        )
        self.assertTrue(Creator.objects.filter(user=user).exists())
        self.assertRedirects(
            self.client.post(reverse('accounts:switch_account_view'), {'view': 'member'}),
            reverse('home'),
        )

    def test_existing_account_requires_password_once_and_keeps_purchases(self):
        owned = self.txn(confirmed=True, product=self.product, buyer_email=self.user.email)
        self.start(next=reverse('wallet:home'))
        response = self.callback(email=self.user.email)
        self.assertRedirects(
            response,
            reverse('accounts:confirm_account') + '?' + urlencode({'next': reverse('wallet:home')}),
        )
        confirmation = self.client.get(response.url)
        self.assertContains(confirmation, 'Connect your existing account')
        self.assertNotContains(confirmation, reverse('accounts:auth0_start'))
        self.assertFalse(Auth0Identity.objects.exists())
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertIn('pending_auth0', self.client.session)
        invalid = self.client.post(
            reverse('accounts:confirm_account'), {'username': self.user.email, 'password': 'wrong'}
        )
        self.assertContains(invalid, 'Connect your existing account')
        self.assertFalse(Auth0Identity.objects.exists())
        success = self.client.post(
            reverse('accounts:confirm_account'),
            {'username': self.user.email, 'password': 'StrongDemo!234'},
        )
        self.assertRedirects(success, reverse('wallet:home'))
        self.assertNotIn('pending_auth0', self.client.session)
        self.assertEqual(Auth0Identity.objects.get().user_id, self.user.pk)
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(User.objects.filter(email=self.user.email).count(), 1)
        self.assertContains(
            self.client.get(reverse('accounts:buyer_settings')), str(owned.reference_id)
        )
        self.client.logout()
        self.start()
        self.callback(email='changed@example.test')
        self.assertEqual(int(self.client.session['_auth_user_id']), self.user.pk)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'creator@example.com')
        self.assertEqual(
            BuyerIdentity.objects.get(pk=self.client.session['buyer_identity_id']).email,
            self.user.email,
        )

    def test_auth0_account_purchases_without_another_email_check(self):
        from apps.payments.models import Transaction

        self.start()
        self.callback(email='buyer@example.test')
        profile = self.client.get(reverse('accounts:creator_profile', args=[self.creator.slug]))
        self.assertEqual(profile.context['visitor_email'], 'buyer@example.test')
        self.assertContains(profile, 'type="hidden" id="checkout-email"')
        self.assertNotContains(profile, 'id="magic-link-form"')
        self.assertNotContains(profile, 'Use your verified email to access your purchases.')
        self.product.price_in_paise = 0
        self.product.save(update_fields=['price_in_paise'])
        response = self.client.post(
            reverse('payments:initiate_checkout'),
            {'product_id': self.product.pk, 'buyer_email': 'different@example.test'},
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(response.json()['is_free'])
        self.assertEqual(
            Transaction.objects.get(product=self.product).buyer_email, 'buyer@example.test'
        )
        self.assertEqual(len(mail.outbox), 0)

    def test_retained_wallet_and_buyer_email_require_original_account_proof(self):
        from apps.payments.wallet_models import Wallet

        identity = BuyerIdentity.objects.create(
            email='retained@example.test', verified_at=timezone.now()
        )
        balance = Wallet.objects.create(buyer=identity, balance_paise=2500)
        self.start()
        self.callback(email=identity.email)
        self.assertFalse(User.objects.filter(email=identity.email).exists())
        self.assertNotIn('buyer_identity_id', self.client.session)
        self.assertRedirects(
            self.client.post(reverse('accounts:confirm_account'), {'email': identity.email}),
            reverse('accounts:confirm_account')
            + '?'
            + urlencode({'next': reverse('accounts:buyer_settings')}),
        )
        self.assertEqual(len(mail.outbox), 1)
        self.assertFalse(Auth0Identity.objects.exists())
        self.client.get(
            reverse('accounts:verify_magic_link'),
            {'token': generate_magic_link_token(identity.email)},
        )
        self.assertEqual(Auth0Identity.objects.get().user.email, identity.email)
        balance.refresh_from_db()
        self.assertEqual(balance.balance_paise, 2500)
        self.assertEqual(self.client.session['buyer_identity_id'], str(identity.pk))

    def test_other_account_and_expired_confirmation_cannot_link(self):
        self.start()
        self.callback(email=self.user.email)
        other = User.objects.create_user('other-auth0', 'other@example.test', 'Other password!234')
        self.client.post(
            reverse('accounts:buyer_signin'),
            {'username': other.email, 'password': 'Other password!234'},
        )
        self.assertFalse(Auth0Identity.objects.exists())
        self.client.logout()
        self.start()
        self.callback(email=self.user.email)
        session = self.client.session
        session['pending_auth0'] = {**session['pending_auth0'], 'created': time.time() - 901}
        session.save()
        self.client.post(
            reverse('accounts:buyer_signin'),
            {'username': self.user.email, 'password': 'StrongDemo!234'},
        )
        self.assertFalse(Auth0Identity.objects.exists())

    def test_staff_inactive_closed_pending_and_ambiguous_accounts_cannot_link(self):
        for kind in ['staff', 'inactive', 'closed', 'pending', 'ambiguous']:
            with self.subTest(kind=kind):
                self.user.is_staff = kind == 'staff'
                self.user.is_active = kind != 'inactive'
                self.user.save()
                self.creator.closed_at = timezone.now() if kind == 'closed' else None
                self.creator.signup_pending = kind == 'pending'
                self.creator.save()
                if kind == 'ambiguous':
                    User.objects.create_user('duplicate-auth0', self.user.email)
                self.start()
                self.callback(email=self.user.email)
                self.assertFalse(Auth0Identity.objects.exists())
                self.assertNotIn('_auth_user_id', self.client.session)
                self.assertNotIn('pending_auth0', self.client.session)

    def test_tenant_and_subject_are_scoped_and_existing_binding_cannot_be_reassigned(self):
        Auth0Identity.objects.create(
            user=self.user, issuer='https://other.auth0.com/', subject='auth0|new'
        )
        self.start()
        self.callback()
        new = User.objects.get(email='new@example.test')
        self.assertEqual(int(self.client.session['_auth_user_id']), new.pk)
        with self.assertRaises(ValidationError):
            auth0_auth.link_identity(self.user, auth0_auth.issuer(), 'auth0|new')
        new.is_active = False
        new.save()
        self.client.logout()
        self.start()
        self.callback()
        self.assertNotIn('_auth_user_id', self.client.session)

    @override_settings(PUBLIC_BASE_URL='https://staging.famscribe.in')
    def test_local_and_provider_logout_are_post_protected_and_clear_account(self):
        self.start()
        self.callback()
        self.assertEqual(self.client.get(reverse('accounts:buyer_logout')).status_code, 405)
        result = self.client.post(reverse('accounts:buyer_logout'))
        self.assertEqual(urlsplit(result.url).netloc, 'fixture.auth0.com')
        query = parse_qs(urlsplit(result.url).query)
        self.assertEqual(query['client_id'], ['fixture-client'])
        self.assertEqual(query['returnTo'], ['https://staging.famscribe.in/'])
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertNotIn('buyer_identity_id', self.client.session)

    @override_settings(GOOGLE_CLIENT_ID='direct-google', GOOGLE_CLIENT_SECRET='direct-secret')
    def test_auth0_signin_only_offers_hosted_login_and_google(self):
        page = self.client.get(reverse('accounts:buyer_signin'))
        self.assertContains(page, reverse('accounts:auth0_start'), count=2)
        self.assertNotContains(page, reverse('accounts:google_start'))
        self.assertContains(page, '<span>Google</span>')
        self.assertNotContains(page, 'Use Google or an email and password.')
        self.assertNotContains(page, 'You can choose Start creating later.')
        self.assertContains(page, 'Sign in or create an account')
        self.assertNotContains(page, 'Use a password')
        self.assertNotContains(page, 'Use an email link')
        self.assertNotContains(page, 'name="password"')
        self.assertNotContains(page, 'name="email"')
        self.assertNotContains(page, '/admin/')
        with override_settings(AUTH0_CLIENT_SECRET=''):
            fallback = self.client.get(reverse('accounts:buyer_signin'))
            self.assertNotContains(fallback, reverse('accounts:auth0_start'))
            self.assertContains(fallback, 'Use a password')
            with patch('apps.accounts.authentication.auth0.exchange_code') as exchange:
                self.client.get(reverse('accounts:auth0_callback'))
                exchange.assert_not_called()

    def test_confirmation_requires_recent_provider_flow_and_csrf(self):
        self.assertRedirects(
            self.client.get(reverse('accounts:confirm_account')), reverse('accounts:buyer_signin')
        )
        self.assertEqual(
            Client(enforce_csrf_checks=True).post(reverse('accounts:confirm_account')).status_code,
            403,
        )
        self.start()
        self.callback(email=self.user.email)
        # Going back to ordinary sign-in must not reopen the legacy panels.
        self.assertNotContains(self.client.get(reverse('accounts:buyer_signin')), 'name="password"')
        for created in [time.time() - 901, time.time() + 60, 'invalid']:
            session = self.client.session
            session['pending_auth0'] = {'created': created}
            session.save()
            self.assertRedirects(
                self.client.post(
                    reverse('accounts:confirm_account'),
                    {'username': self.user.email, 'password': 'StrongDemo!234'},
                ),
                reverse('accounts:buyer_signin'),
            )
            self.assertNotIn('pending_auth0', self.client.session)
            self.assertNotIn('_auth_user_id', self.client.session)
            self.assertFalse(Auth0Identity.objects.exists())

    def test_provider_outage_returns_a_recoverable_signin_screen(self):
        self.start()
        with patch(
            'apps.accounts.authentication.auth0.exchange_code', side_effect=requests.Timeout
        ):
            result = self.client.get(
                reverse('accounts:auth0_callback'), {'state': self.flow['state'], 'code': 'fixture'}
            )
        self.assertRedirects(result, reverse('accounts:buyer_signin'))
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_signed_tokens_validate_signature_tenant_audience_expiry_and_nonce(self):
        self.start()
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        wrong_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
        jwk.update(kid='fixture-key', use='sig')
        claims = {
            'iss': auth0_auth.issuer(),
            'aud': 'fixture-client',
            'sub': 'google-oauth2|fixture',
            'email': 'new@example.test',
            'email_verified': True,
            'nonce': self.flow['nonce'],
            'iat': int(time.time()),
            'exp': int(time.time()) + 300,
        }

        def exchange(changes=None, signing_key=key, alg='RS256', kid='fixture-key', jwks=None):
            token = jwt.encode(
                {**claims, **(changes or {})}, signing_key, algorithm=alg, headers={'kid': kid}
            )
            token_response = Mock(status_code=200, content=b'{}')
            token_response.json.return_value = {'id_token': token}
            keys_response = Mock(status_code=200, content=b'{}')
            keys_response.json.return_value = {'keys': jwks or [jwk]}
            with patch(
                'apps.accounts.authentication.auth0.requests.request',
                side_effect=[token_response, keys_response],
            ) as network:
                result = auth0_auth.exchange_code('fixture-code', self.flow)
                self.assertEqual(
                    network.call_args_list[0].args,
                    ('POST', 'https://fixture.auth0.com/oauth/token'),
                )
                self.assertEqual(
                    network.call_args_list[1].args,
                    ('GET', 'https://fixture.auth0.com/.well-known/jwks.json'),
                )
                self.assertFalse(network.call_args_list[0].kwargs['allow_redirects'])
                self.assertEqual(
                    network.call_args_list[0].kwargs['data']['code_verifier'], self.flow['verifier']
                )
                return result

        self.assertEqual(exchange()['subject'], 'google-oauth2|fixture')
        for changes in [
            {'iss': 'https://other.auth0.com/'},
            {'aud': 'other'},
            {'nonce': 'wrong'},
            {'email_verified': False},
            {'exp': time.time() - 1},
            {'iat': time.time() + 500},
            {'azp': 'other'},
            {'aud': ['fixture-client', 'other']},
            {'sub': ''},
            {'email': 'invalid'},
        ]:
            with (
                self.subTest(changes=changes),
                self.assertRaises((ValueError, ValidationError, jwt.PyJWTError)),
            ):
                exchange(changes)
        with self.assertRaises(jwt.PyJWTError):
            exchange(signing_key=wrong_key)
        with self.assertRaises(ValueError):
            exchange(signing_key='fixture-secret' * 3, alg='HS256')
        with self.assertRaises(ValueError):
            exchange(kid='unknown')
        with self.assertRaises(ValueError):
            exchange(jwks=[jwk, jwk])

    def test_domain_configuration_cannot_add_paths_ports_or_credentials(self):
        for domain in [
            'https://fixture.auth0.com',
            'fixture.auth0.com/path',
            'user@host.com',
            'host.com:443',
        ]:
            with override_settings(AUTH0_DOMAIN=domain), self.assertRaises(ValueError):
                auth0_auth.issuer()
