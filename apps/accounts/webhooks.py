"""Historical import path for the shared signed payment webhook handler."""

from apps.payments.webhooks import razorpay_webhook_view

__all__ = ['razorpay_webhook_view']
