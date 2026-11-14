from django.apps import AppConfig


class PaymentsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.payments'
    verbose_name = 'Payments & Transactions'

    def ready(self):
        """
        Import signals module so Django registers signal receivers on startup.

        This is the standard Django pattern for connecting signals.
        Without this, any @receiver decorators in signals.py would never
        be discovered, and cross-app event handlers would silently fail.

        See: https://docs.djangoproject.com/en/5.2/topics/signals/#connecting-receiver-functions
        """
        import apps.payments.signals  # noqa: F401

