from django.urls import path

from apps.payments import wallet_views as views

app_name = 'wallet'
urlpatterns = [
    path('wallet/', views.home, name='home'),
    path('wallet/fund/', views.start_funding, name='fund'),
    path('wallet/funding/<uuid:reference>/', views.topup_status, name='topup'),
    path('wallet/funding/<uuid:reference>/recheck/', views.recheck_topup, name='recheck'),
    path('wallet/renewals/<int:tier_id>/', views.subscription, name='subscription'),
]
