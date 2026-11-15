from django.apps import AppConfig


class PaymentsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.payments'
    verbose_name = 'Payments & Transactions'

    def ready(self):
        """Start the local demo renewal worker only when demo settings allow it."""
        from apps.payments.demo_renewals import start

        start()
