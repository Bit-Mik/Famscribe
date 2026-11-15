"""Local managed demo only. The thread dies with the server and never calls providers."""

import logging
import threading

from django.conf import settings


def start():
    if not (
        getattr(settings, 'IS_DEMO', False)
        and settings.FAMSCRIBE_DEV_INSTANCE
        and settings.WALLET_ENABLED
    ):
        return

    def run():
        from django.db import close_old_connections
        from django.utils import timezone

        from apps.payments.models import WalletSubscription
        from apps.payments.renewals import activate_checkout, pending_activations
        from apps.payments.wallet import renew_subscription

        while True:
            threading.Event().wait(60)
            try:
                close_old_connections()
                for transaction_id in pending_activations():
                    activate_checkout(transaction_id)
                ids = list(
                    WalletSubscription.objects.filter(
                        enabled=True, wallet__is_demo=True, next_due_at__lte=timezone.now()
                    )
                    .order_by('pk')
                    .values_list('pk', flat=True)[:100]
                )
                for pk in ids:
                    renew_subscription(pk)
            except Exception:
                logging.getLogger(__name__).warning('Demo wallet renewal batch needs attention.')
            finally:
                close_old_connections()

    threading.Thread(target=run, daemon=True, name='demo-wallet-renewals').start()
