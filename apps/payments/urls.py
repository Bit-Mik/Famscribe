from django.urls import path

from . import purchases, views

app_name = 'payments'

urlpatterns = [
    path('purchases/<uuid:reference_id>/', purchases.status_view, name='purchase_status'),
    path('purchases/<uuid:reference_id>/recheck/', purchases.recheck_view, name='recheck_purchase'),
    path('checkout/', views.initiate_checkout_view, name='initiate_checkout'),
    path('verify/', views.verify_payment_view, name='verify_payment'),
    path('webhook/razorpay/', views.razorpay_webhook_view, name='razorpay_webhook'),
]
