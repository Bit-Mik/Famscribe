import base64
import json
import time
from datetime import datetime, timedelta
from datetime import timezone as datetime_timezone
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID
from django.contrib.auth.models import User
from django.core import mail
from django.core.exceptions import ValidationError
from django.test import Client, override_settings
from django.urls import reverse
from google.auth.exceptions import GoogleAuthError, TransportError

from apps.accounts.authentication import google as google_auth
from apps.accounts.models import Creator, GoogleIdentity
from apps.accounts.services import generate_magic_link_token
from apps.common.test_support import ProjectTestCase


@override_settings(GOOGLE_CLIENT_ID='fixture-client', GOOGLE_CLIENT_SECRET='fixture-secret')
class AuthenticationOptionsTests(ProjectTestCase):
    def start(self, intent='creator'):
        response = self.client.post(
            reverse('accounts:google_start'), {'intent': intent, 'next': 'https://evil.example/'}
        )
        self.assertEqual(response.status_code, 302)
        self.flow = self.client.session['google_oauth']
        return response

    def callback(self, claims=None, **query):
        query = {'state': self.flow['state'], 'code': 'fixture-code', **query}
        with patch(
            'apps.accounts.authentication.google.exchange_code',
            return_value=claims or {'subject': 'fixture-subject', 'email': 'new@example.test'},
        ):
            return self.client.get(reverse('accounts:google_callback'), query)

    def email_link(self, user=None, purpose='creator_signin', email=None, client=None):
        token = generate_magic_link_token(email or user.email, purpose=purpose, user=user)
        return (client or self.client).get(
            reverse('accounts:verify_magic_link'), {'token': token, 'next': '/creator/dashboard/'}
        )

    def test_start_is_post_csrf_protected_and_has_pkce_nonce_fixed_callback(self):
        self.assertEqual(self.client.get(reverse('accounts:google_start')).status_code, 405)
        self.assertEqual(
            Client(enforce_csrf_checks=True).post(reverse('accounts:google_start')).status_code, 403
        )
        response = self.start()
        query = parse_qs(urlsplit(response.url).query)
        self.assertEqual(query['code_challenge_method'], ['S256'])
        self.assertEqual(query['nonce'], [self.flow['nonce']])
        self.assertTrue(query['code_challenge'][0])
        self.assertEqual(self.flow['next'], reverse('accounts:buyer_settings'))
        self.assertTrue(self.flow['callback'].endswith('/creator/auth/google/callback/'))

    def test_bad_state_expired_state_and_replay_never_exchange(self):
        for kind in ['missing', 'bad', 'expired']:
            self.start()
            session = self.client.session
            if kind == 'expired':
                flow = session['google_oauth']
                flow['created'] = time.time() - 601
                session['google_oauth'] = flow
                session.save()
            query = {'state': 'bad' if kind == 'bad' else self.flow['state'], 'code': 'fixture'}
            if kind == 'missing':
                query.pop('state')
            with patch('apps.accounts.authentication.google.exchange_code') as exchange:
                self.client.get(reverse('accounts:google_callback'), query)
                exchange.assert_not_called()
            self.assertNotIn('google_oauth', self.client.session)
        self.start()
        self.callback()
        with patch('apps.accounts.authentication.google.exchange_code') as exchange:
            self.client.get(
                reverse('accounts:google_callback'),
                {'state': self.flow['state'], 'code': 'fixture'},
            )
            exchange.assert_not_called()

    def test_google_member_has_no_creator_password_or_admin_privileges_and_can_explicitly_set_up(
        self,
    ):
        self.start()
        self.callback()
        user = User.objects.get(email='new@example.test')
        self.assertFalse(user.has_usable_password())
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertEqual(GoogleIdentity.objects.get(subject='fixture-subject').user, user)
        self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)
        self.assertFalse(Creator.objects.filter(user=user).exists())
        self.assertEqual(self.client.session['account_view'], 'member')
        self.client.post(
            reverse('accounts:start_creating'),
            {
                'name': 'Sample Artist',
                'page_address': 'sample-artist',
                'bio': 'I make art.',
                'publish_as_creator': 'on',
            },
        )
        self.assertTrue(Creator.objects.filter(user=user).exists())
        self.client.post(
            reverse('accounts:deactivate_creator'), {'confirm_email': 'wrong@example.test'}
        )
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        session = self.client.session
        session['creator_authenticated_at'] = time.time() - 601
        session.save()
        self.client.post(reverse('accounts:deactivate_creator'), {'confirm_email': user.email})
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.email_link(user)
        self.client.post(reverse('accounts:deactivate_creator'), {'confirm_email': user.email})
        user.refresh_from_db()
        self.assertFalse(user.is_active)

    def test_existing_email_requires_proof_and_only_same_account_can_link(self):
        self.start()
        self.callback({'subject': 'existing-sub', 'email': self.user.email})
        self.assertFalse(GoogleIdentity.objects.exists())
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertIn('pending_google', self.client.session)
        other = User.objects.create_user('other', 'other@example.test', 'strong-password')
        Creator.objects.create(user=other, slug='other')
        self.email_link(other)
        self.assertFalse(GoogleIdentity.objects.exists())
        self.start()
        self.callback({'subject': 'existing-sub', 'email': self.user.email})
        self.email_link(self.user)
        self.assertEqual(GoogleIdentity.objects.get(subject='existing-sub').user_id, self.user.pk)

    def test_expired_pending_link_cannot_link_google(self):
        self.start()
        self.callback({'subject': 'expired-sub', 'email': self.user.email})
        session = self.client.session
        pending = session['pending_google']
        pending['created'] -= 901
        session['pending_google'] = pending
        session.save()
        self.email_link(self.user)
        self.assertFalse(GoogleIdentity.objects.exists())
        self.assertIn('_auth_user_id', self.client.session)

    def test_authoritative_google_email_reuses_account_without_sending_email(self):
        self.user.email = 'existing@gmail.com'
        self.user.save(update_fields=['email'])
        owned = self.txn(confirmed=True, product=self.product, buyer_email=self.user.email)
        self.start()
        self.callback(
            {'subject': 'gmail-owner', 'email': self.user.email, 'email_authoritative': True}
        )
        self.assertEqual(int(self.client.session['_auth_user_id']), self.user.pk)
        self.assertEqual(GoogleIdentity.objects.get(subject='gmail-owner').user_id, self.user.pk)
        self.assertEqual(len(mail.outbox), 0)
        self.assertNotIn('pending_google', self.client.session)
        self.assertContains(
            self.client.get(reverse('accounts:buyer_settings')), str(owned.reference_id)
        )

    def test_third_party_google_can_link_with_password_without_email(self):
        self.start()
        self.callback(
            {'subject': 'third-party', 'email': self.user.email, 'email_authoritative': False}
        )
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertFalse(GoogleIdentity.objects.exists())
        self.client.post(
            reverse('accounts:buyer_signin'),
            {'username': self.user.email, 'password': 'StrongDemo!234'},
        )
        self.assertEqual(GoogleIdentity.objects.get(subject='third-party').user_id, self.user.pk)
        self.assertEqual(len(mail.outbox), 0)

    def test_unlinked_third_party_google_cannot_claim_retained_buyer_identity(self):
        from apps.accounts.models import BuyerIdentity

        BuyerIdentity.objects.create(email='retained@example.test')
        self.start()
        self.callback(
            {
                'subject': 'retained-sub',
                'email': 'retained@example.test',
                'email_authoritative': False,
            }
        )
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertNotIn('buyer_identity_id', self.client.session)
        self.assertFalse(User.objects.filter(email='retained@example.test').exists())
        self.email_link(email='retained@example.test', purpose='buyer')
        self.assertEqual(
            GoogleIdentity.objects.get(subject='retained-sub').user.email, 'retained@example.test'
        )

    def test_stable_subject_uses_owner_and_does_not_rewrite_email(self):
        GoogleIdentity.objects.create(user=self.user, subject='owner-sub')
        self.start()
        self.callback({'subject': 'owner-sub', 'email': 'changed@example.test'})
        self.assertEqual(int(self.client.session['_auth_user_id']), self.user.pk)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'creator@example.com')
        from apps.accounts.models import BuyerIdentity

        buyer = BuyerIdentity.objects.get(pk=self.client.session['buyer_identity_id'])
        self.assertEqual(buyer.email, self.user.email)
        other = User.objects.create_user('other', 'other@example.test', 'strong-password')
        Creator.objects.create(user=other, slug='other')
        with self.assertRaises(ValidationError):
            google_auth.link_identity(other, 'owner-sub')

    def test_google_buyer_does_not_create_creator(self):
        self.start(intent='buyer')
        self.callback()
        self.assertIn('_auth_user_id', self.client.session)
        self.assertFalse(Creator.objects.filter(user__email='new@example.test').exists())
        self.assertIn('buyer_identity_id', self.client.session)

    def test_email_signin_is_single_use_and_no_staff_or_closed_access(self):
        token = generate_magic_link_token(self.user.email, purpose='creator_signin', user=self.user)
        self.client.get(reverse('accounts:verify_magic_link'), {'token': token})
        self.assertEqual(int(self.client.session['_auth_user_id']), self.user.pk)
        another = Client()
        another.get(reverse('accounts:verify_magic_link'), {'token': token})
        self.assertNotIn('_auth_user_id', another.session)
        for kind in ['staff', 'inactive', 'closed']:
            self.client.logout()
            self.user.is_active = kind != 'inactive'
            self.user.is_staff = kind == 'staff'
            self.user.save()
            self.creator.closed_at = (
                datetime.now(datetime_timezone.utc) if kind == 'closed' else None
            )
            self.creator.save()
            self.email_link(self.user)
            self.assertNotIn('_auth_user_id', self.client.session)
            self.start()
            self.callback({'subject': 'blocked', 'email': self.user.email})
            self.assertNotIn('_auth_user_id', self.client.session)

    def test_email_signup_only_creates_after_proof_and_unknown_login_is_generic(self):
        url = reverse('accounts:creator_email_signup')
        response = self.client.post(url, {'email': 'email-new@example.test'})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(User.objects.filter(email='email-new@example.test').exists())
        token = parse_qs(urlsplit(mail.outbox[-1].body.split('\n\n')[1]).query)['token'][0]
        self.client.get(reverse('accounts:verify_magic_link'), {'token': token})
        user = User.objects.get(email='email-new@example.test')
        self.assertFalse(user.has_usable_password())
        self.client.logout()
        mail.outbox.clear()
        known = self.client.post(
            reverse('accounts:creator_email'), {'email': self.user.email}, follow=True
        )
        self.assertEqual(len(mail.outbox), 1)
        unknown = self.client.post(
            reverse('accounts:creator_email'), {'email': 'unknown@example.test'}, follow=True
        )
        self.assertEqual(len(mail.outbox), 2)
        message = 'Check your email for the sign-in link.'
        self.assertContains(known, message)
        self.assertContains(unknown, message)

    def test_provider_transport_failure_is_recoverable(self):
        self.start()
        with patch(
            'apps.accounts.authentication.google.exchange_code',
            side_effect=TransportError('fixture unavailable'),
        ):
            response = self.client.get(
                reverse('accounts:google_callback'),
                {'state': self.flow['state'], 'code': 'fixture'},
                follow=True,
            )
        self.assertContains(response, 'Google sign-in could not be completed.')

    @override_settings(GOOGLE_CLIENT_ID='', GOOGLE_CLIENT_SECRET='')
    def test_unconfigured_google_is_hidden_and_cannot_start(self):
        page = self.client.get(reverse('accounts:buyer_signin'))
        self.assertNotContains(page, '<span>Google</span>')
        self.assertNotContains(page, reverse('accounts:google_start'))
        with patch('apps.accounts.authentication.google.authorization_url') as start:
            self.client.post(reverse('accounts:google_start'))
            start.assert_not_called()

    def test_password_check_uses_actual_rules_without_echoing_password(self):
        url = reverse('accounts:password_check')

        def check(password, username='author', email='author@example.test'):
            response = self.client.post(
                url,
                json.dumps({'password': password, 'username': username, 'email': email}),
                content_type='application/json',
            )
            self.assertEqual(response.status_code, 200)
            self.assertIn('no-store', response['Cache-Control'])
            self.assertNotIn(password, response.content.decode())
            return {row['id']: row['satisfied'] for row in response.json()['rules']}

        result = check('12345678')
        self.assertTrue(result['MinimumLengthValidator'])
        self.assertFalse(result['CommonPasswordValidator'])
        self.assertFalse(result['NumericPasswordValidator'])
        result = check('author@example.test')
        self.assertFalse(result['UserAttributeSimilarityValidator'])
        result = check('A fresh password !2026')
        self.assertTrue(all(result.values()))
        self.assertEqual(
            Client(enforce_csrf_checks=True)
            .post(url, '{}', content_type='application/json')
            .status_code,
            403,
        )
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(
            self.client.post(
                url, json.dumps({'password': 'x' * 1025}), content_type='application/json'
            ).status_code,
            400,
        )
        with patch('apps.accounts.authentication.views.rate_limit', return_value=False):
            self.assertEqual(
                self.client.post(url, '{}', content_type='application/json').status_code, 429
            )


@override_settings(GOOGLE_CLIENT_ID='fixture-client', GOOGLE_CLIENT_SECRET='fixture-secret')
class GoogleTokenVerificationTests(ProjectTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Google fixture')])
        cls.cert = (
            (
                x509.CertificateBuilder()
                .subject_name(name)
                .issuer_name(name)
                .public_key(cls.key.public_key())
                .serial_number(x509.random_serial_number())
                .not_valid_before(datetime.now(datetime_timezone.utc) - timedelta(days=1))
                .not_valid_after(datetime.now(datetime_timezone.utc) + timedelta(days=1))
                .sign(cls.key, hashes.SHA256())
            )
            .public_bytes(serialization.Encoding.PEM)
            .decode()
        )

    def jwt(self, claims, bad_signature=False):
        def encode(value):
            return base64.urlsafe_b64encode(value).rstrip(b'=')

        signing = b'.'.join(
            [
                encode(json.dumps({'alg': 'RS256', 'kid': 'fixture'}).encode()),
                encode(json.dumps(claims).encode()),
            ]
        )
        signature = self.key.sign(signing, padding.PKCS1v15(), hashes.SHA256())
        if bad_signature:
            signature = b'bad-signature'
        return (signing + b'.' + encode(signature)).decode()

    def test_signature_audience_issuer_expiry_nonce_and_verified_email(self):
        claims = {
            'sub': 'fixture-sub',
            'email': 'person@example.test',
            'email_verified': True,
            'iss': 'https://accounts.google.com',
            'aud': 'fixture-client',
            'nonce': 'fixture-nonce',
            'iat': int(time.time()) - 1,
            'exp': int(time.time()) + 300,
        }
        flow = {
            'callback': 'http://localhost/callback',
            'verifier': 'fixture-verifier',
            'nonce': 'fixture-nonce',
        }

        def perform(values, bad_signature=False):
            token_response = Mock(status_code=200, content=b'fixture')
            token_response.json.return_value = {'id_token': self.jwt(values, bad_signature)}
            cert_response = Mock(
                status_code=200, content=json.dumps({'fixture': self.cert}).encode()
            )
            with patch('requests.request', side_effect=[token_response, cert_response]) as http:
                result = google_auth.exchange_code('fixture-code', flow)
                self.assertFalse(http.call_args_list[0].kwargs['allow_redirects'])
                self.assertEqual(
                    http.call_args_list[0].kwargs['data']['code_verifier'], 'fixture-verifier'
                )
                return result

        self.assertEqual(
            perform(claims),
            {
                'subject': 'fixture-sub',
                'email': 'person@example.test',
                'email_authoritative': False,
            },
        )
        self.assertTrue(perform({**claims, 'email': 'person@gmail.com'})['email_authoritative'])
        self.assertTrue(perform({**claims, 'hd': 'example.test'})['email_authoritative'])
        for change in [
            {'aud': 'another-client'},
            {'iss': 'https://evil.example'},
            {'exp': int(time.time()) - 60},
            {'nonce': 'other'},
            {'email_verified': False},
            {'azp': 'other'},
            {'sub': ''},
            {'email': 'invalid'},
        ]:
            with (
                self.subTest(change=change),
                self.assertRaises((ValueError, ValidationError, GoogleAuthError)),
            ):
                perform({**claims, **change})
        with self.assertRaises(ValueError):
            perform(claims, True)
        with self.assertRaises(ValueError):
            google_auth.certificate_request('https://evil.example/')
