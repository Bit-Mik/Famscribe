from django.urls import path
from . import views

app_name = 'payments'

urlpatterns = [
    path('checkout/', views.initiate_checkout_view, name='initiate_checkout'),
    path('verify/', views.verify_payment_view, name='verify_payment'),
    path('webhook/razorpay/', views.razorpay_webhook_view, name='razorpay_webhook'),
]
