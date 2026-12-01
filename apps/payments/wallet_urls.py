from django.urls import path

from apps.payments import wallet_views
from apps.payments.views import start_funding_view

app_name = 'wallet'
urlpatterns = [
    path('wallet/', wallet_views.home, name='home'),
    path('wallet/fund/', start_funding_view, name='fund'),
    path('wallet/funding/<uuid:reference>/', wallet_views.topup_status, name='topup'),
    path('wallet/funding/<uuid:reference>/recheck/', wallet_views.recheck_topup, name='recheck'),
    path('wallet/renewals/<int:tier_id>/', wallet_views.subscription, name='subscription'),
]
