from django.urls import path
from django.views.generic import RedirectView
from apps.analytics import views

app_name = 'analytics'

urlpatterns = [
    path('dashboard/', views.dashboard_overview_view, name='dashboard_root'),
    path('dashboard/earnings/', views.earnings_view, name='earnings'),
    path('dashboard/payouts/', views.payouts_view, name='payouts'),
    path('dashboard/payouts/request/', views.request_payout_view, name='request_payout'),
    path('dashboard/audience/', views.audience_view, name='audience'),
    path('dashboard/analytics/', views.analytics_view, name='analytics'),
]
