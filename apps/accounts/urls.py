"""
Accounts URL Configuration
============================
Public-facing URLs for creator profiles.

The creator profile is intentionally at the root level (/<slug>/)
to give creators clean, shareable link-in-bio URLs.
"""

from django.contrib.auth import views as django_auth_views
from django.urls import path, reverse_lazy

from apps.accounts import views
from apps.accounts.authentication import accounts as account_auth
from apps.accounts.authentication import auth0_views
from apps.accounts.authentication import views as auth_views
from apps.accounts.views import modes as account_views
from apps.accounts.views import offers
from apps.accounts.views.setup import page_address_suggestion_view
from apps.payments.webhooks import razorpay_webhook_view

app_name = 'accounts'

urlpatterns = [
    path('auth/auth0/start/', auth0_views.start_view, name='auth0_start'),
    path('auth/auth0/callback/', auth0_views.callback_view, name='auth0_callback'),
    path('account/switch-view/', account_views.switch_account_view, name='switch_account_view'),
    path('account/start-creating/', views.creator_signup_view, name='start_creating'),
    path('account/page-address/', page_address_suggestion_view, name='page_address_suggestion'),
    path('auth/creator-email/', auth_views.creator_email_view, name='creator_email'),
    path(
        'auth/creator-email/signup/',
        auth_views.creator_email_view,
        {'signup': True},
        name='creator_email_signup',
    ),
    path('auth/password-check/', auth_views.password_check_view, name='password_check'),
    path('auth/google/start/', auth_views.google_start_view, name='google_start'),
    path('auth/google/callback/', auth_views.google_callback_view, name='google_callback'),
    path('auth/sign-in/', views.buyer_signin_view, name='buyer_signin'),
    path('auth/confirm-account/', account_auth.confirm_account_view, name='confirm_account'),
    path('dashboard/signup/', views.creator_signup_view, name='creator_signup'),
    path('dashboard/close-account/', views.deactivate_creator_view, name='deactivate_creator'),
    path(
        'memberships/<int:tier_id>/cancel/', views.cancel_membership_view, name='cancel_membership'
    ),
    path(
        'auth/password-reset/',
        views.ThrottledPasswordResetView.as_view(
            template_name='accounts/auth_form.html',
            email_template_name='accounts/password_reset_email.txt',
            subject_template_name='accounts/password_reset_subject.txt',
            success_url=reverse_lazy('accounts:password_reset_done'),
        ),
        name='password_reset',
    ),
    path(
        'auth/password-reset/done/',
        django_auth_views.PasswordResetDoneView.as_view(
            template_name='accounts/password_reset_done.html'
        ),
        name='password_reset_done',
    ),
    path(
        'auth/reset/<uidb64>/<token>/',
        django_auth_views.PasswordResetConfirmView.as_view(
            template_name='accounts/auth_form.html',
            success_url=reverse_lazy('accounts:password_reset_complete'),
        ),
        name='password_reset_confirm',
    ),
    path(
        'auth/reset/complete/',
        django_auth_views.PasswordResetCompleteView.as_view(
            template_name='accounts/password_reset_done.html'
        ),
        name='password_reset_complete',
    ),
    # ── Dashboard (Auth) ────────────────────────────────────────
    path('dashboard/login/', views.creator_login_view, name='creator_login'),
    path('dashboard/logout/', views.creator_logout_view, name='creator_logout'),
    path('dashboard/settings/', views.settings_dashboard_view, name='settings_dashboard'),
    path('dashboard/buyer-settings/', views.buyer_settings_view, name='buyer_settings'),
    path('dashboard/check-slug/', views.check_slug_view, name='check_slug'),
    path('dashboard/kyc-mock-submit/', views.kyc_mock_submit_view, name='kyc_mock_submit'),
    path('dashboard/kyc-onboarding/', views.kyc_onboarding_redirect_view, name='kyc_onboarding'),
    path('dashboard/add-bank-account/', views.add_bank_account_view, name='add_bank_account'),
    # ── Buyer Magic Link Auth ───────────────────────────────────
    path('auth/magic-link/request/', views.request_magic_link_view, name='request_magic_link'),
    path('auth/magic-link/verify/', views.verify_magic_link_view, name='verify_magic_link'),
    path('auth/buyer-logout/', views.buyer_logout_view, name='buyer_logout'),
    # ── Webhooks ────────────────────────────────────────────────
    path('webhooks/razorpay/', razorpay_webhook_view, name='razorpay_webhook'),
    # ── Public ──────────────────────────────────────────────────
    path('<slug:slug>/posts/<int:post_id>/', offers.post_detail_view, name='post_detail'),
    path(
        '<slug:slug>/memberships/<int:tier_id>/',
        offers.membership_detail_view,
        name='membership_detail',
    ),
    path('<slug:slug>/', views.creator_profile_view, name='creator_profile'),
]
