"""Regression coverage for callers loaded before the account package reorganization."""

from importlib import import_module
from types import ModuleType

from django.test import override_settings
from django.urls import path

from apps.common.test_support import ProjectTestCase


class AccountImportCompatibilityTests(ProjectTestCase):
    def test_legacy_signin_dispatcher_still_renders_after_module_move(self):
        def legacy_dispatch(request):
            # The pre-refactor running view did this import on its first sign-in request.
            from apps.accounts.account_auth import signin_view

            return signin_view(request)

        urlconf = ModuleType('legacy_signin_fixture')
        urlconf.urlpatterns = [
            path('_legacy-signin/', legacy_dispatch),
            *import_module('famscribe_project.urls').urlpatterns,
        ]
        with override_settings(ROOT_URLCONF=urlconf):
            response = self.client.get('/_legacy-signin/')
        self.assertContains(response, 'Sign in to Famscribe')
        self.assertContains(response, 'Use a password')

    def test_existing_import_contracts_keep_one_implementation(self):
        contracts = [
            ('account_auth', 'authentication.accounts', 'member_session'),
            ('auth_views', 'authentication.sessions', 'creator_session'),
            ('google_auth', 'authentication.google', 'exchange_code'),
            ('auth0_auth', 'authentication.auth0', 'exchange_code'),
            ('auth0_views', 'authentication.auth0_views', 'callback_view'),
            ('password_policy', 'authentication.passwords', 'password_rules'),
            ('creator_setup', 'views.setup', 'setup_view'),
            ('account_views', 'views.modes', 'switch_account_view'),
            ('offers', 'views.offers', 'post_detail_view'),
            ('bloom', 'page_addresses', 'is_slug_available'),
            ('views_mock_kyc', 'views.creator', 'kyc_mock_submit_view'),
        ]
        for legacy, current, name in contracts:
            with self.subTest(module=legacy):
                self.assertIs(
                    getattr(import_module('apps.accounts.' + legacy), name),
                    getattr(import_module('apps.accounts.' + current), name),
                )
