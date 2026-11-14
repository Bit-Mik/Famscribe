"""
Payments Signals — Event-Driven Cross-App Communication
=========================================================
Custom Django signals for the payments domain.

Architecture Rules:
- Signals are how the payments app communicates with other apps
  (e.g., analytics, notifications) WITHOUT direct imports.
- The payments app SENDS signals. Other apps RECEIVE them.
- This keeps the modular monolith boundaries clean.

Usage (sender — in payments/services.py):
    from apps.payments.signals import payment_successful_event

    payment_successful_event.send(
        sender=Transaction,
        transaction=transaction_instance,
        creator=creator_instance,
    )

Usage (receiver — in analytics/signals.py):
    from django.dispatch import receiver
    from apps.payments.signals import payment_successful_event

    @receiver(payment_successful_event)
    def record_payment_analytics(sender, transaction, creator, **kwargs):
        # Record analytics data without importing payments models directly
        ...
"""

import django.dispatch

# ── Custom Signals ──────────────────────────────────────────────

# Emitted by `complete_transaction()` in services.py after a payment
# is verified and the Transaction status is updated to 'successful'.
# Provides:
#   - transaction: The Transaction model instance that was completed.
#   - creator: The Creator model instance who received the payment.
payment_successful_event = django.dispatch.Signal()

# Future signals to add:
# payment_failed_event = django.dispatch.Signal()
# payment_refunded_event = django.dispatch.Signal()
