"""
Accounts URL Configuration
============================
Public-facing URLs for creator profiles.

The creator profile is intentionally at the root level (/<slug>/)
to give creators clean, shareable link-in-bio URLs.
"""

from django.urls import path, reverse_lazy
from django.contrib.auth import views as auth_views

from apps.accounts import views
from apps.accounts import webhooks

app_name = 'accounts'

urlpatterns = [
    path('auth/sign-in/', views.buyer_signin_view, name='buyer_signin'),
    path('dashboard/signup/', views.creator_signup_view, name='creator_signup'),
    path('dashboard/close-account/', views.deactivate_creator_view, name='deactivate_creator'),
    path('memberships/<int:tier_id>/cancel/', views.cancel_membership_view, name='cancel_membership'),
    path('auth/password-reset/', views.ThrottledPasswordResetView.as_view(template_name='accounts/auth_form.html', email_template_name='accounts/password_reset_email.txt', subject_template_name='accounts/password_reset_subject.txt', success_url=reverse_lazy('accounts:password_reset_done')), name='password_reset'),
    path('auth/password-reset/done/', auth_views.PasswordResetDoneView.as_view(template_name='accounts/password_reset_done.html'), name='password_reset_done'),
    path('auth/reset/<uidb64>/<token>/', auth_views.PasswordResetConfirmView.as_view(template_name='accounts/auth_form.html', success_url=reverse_lazy('accounts:password_reset_complete')), name='password_reset_confirm'),
    path('auth/reset/complete/', auth_views.PasswordResetCompleteView.as_view(template_name='accounts/password_reset_done.html'), name='password_reset_complete'),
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
    path('webhooks/razorpay/', webhooks.razorpay_webhook_view, name='razorpay_webhook'),

    # ── Public ──────────────────────────────────────────────────
    path('<slug:slug>/', views.creator_profile_view, name='creator_profile'),
]
