from django.urls import path

from apps.payments import views

app_name = 'payments'

urlpatterns = [
    path('checkout/', views.initiate_checkout_view, name='initiate_checkout'),
    path('verify/', views.verify_payment_view, name='verify_payment'),
    path('wallet/fund/', views.start_funding_view, name='fund_wallet'),
]
