"""
URL configuration for famscribe_project project.

Route Map:
    /admin/              → Django Admin
    /creator/<slug>/     → Public Creator Profile (link-in-bio)
    /payments/           → Checkout & webhook endpoints (Phase 1)
"""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

from apps.accounts import views as accounts_views
from apps.common import health, support
from apps.common.views import media_view

urlpatterns = [
    path('api/v1/', include('famscribe_project.api_urls')),
    path('', include('apps.payments.wallet_urls')),
    path('help/', support.help_view, name='help'),
    path('pricing/', support.pricing_view, name='pricing'),
    path('support/', support.support_view, name='support'),
    path('support/<uuid:reference>/', support.ticket_view, name='support_ticket'),
    path('health/live/', health.live, name='health_live'),
    path('health/ready/', health.ready, name='health_ready'),
    path('media/<path:name>', media_view, name='media'),
    # ── Django Admin ────────────────────────────────────────────
    path('admin/', admin.site.urls),
    # ── Creator Dashboard ───────────────────────────────────────
    path(
        'dashboard/', RedirectView.as_view(pattern_name='analytics:dashboard_root', permanent=False)
    ),
    path('creator/', include('apps.analytics.urls')),
    # ── Chat & Direct Messaging ─────────────────────────────────
    path('', include('apps.chat.urls')),
    # ── Public Creator Profiles ─────────────────────────────────
    # e.g., /creator/john-doe/
    path('creator/', include('apps.accounts.urls')),
    # ── Payments (checkout, webhooks) ───────────────────────────
    # e.g., /payments/checkout/, /payments/webhook/
    path('payments/', include('apps.payments.urls')),
    path('', include('apps.products.urls')),
    path('', include('apps.content.urls')),
    # ── Global Explore / Discovery ──────────────────────────────
    path('', accounts_views.explore_view, name='home'),
]

if settings.DEBUG:
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
