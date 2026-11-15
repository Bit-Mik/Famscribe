"""Activate checkout renewal consent after capture, with replay and cancellation protection."""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.common.security import creator_write_lock
from apps.payments.models import MembershipPeriod, Transaction, WalletSubscription


def queue_activation(txn):
    if txn.wallet_renewal_consent_at and txn.tier_id:
        transaction.on_commit(lambda: activate_checkout(txn.pk), robust=True)


def activate_checkout(transaction_id):
    from apps.payments import wallet

    if not settings.WALLET_ENABLED:
        return False
    initial = Transaction.objects.get(pk=transaction_id)
    if not initial.tier_id or not initial.wallet_renewal_consent_at:
        return False
    current_wallet = wallet.wallet_for(initial.buyer_email)
    with wallet.wallet_lock(current_wallet) as locked, creator_write_lock(initial.creator_id):
        txn = (
            Transaction.objects.select_for_update(of=('self',))
            .select_related('tier__creator')
            .get(pk=initial.pk)
        )
        if txn.wallet_renewal_processed_at or txn.status != 'successful' or not txn.captured_at:
            return False
        existing = WalletSubscription.objects.filter(wallet=locked, tier=txn.tier).first()
        if not existing or existing.consent_at < txn.wallet_renewal_consent_at:
            period = MembershipPeriod.objects.filter(
                transaction=txn, revoked_at__isnull=True, expires_at__gt=timezone.now()
            ).first()
            if period:
                try:
                    wallet.set_subscription(
                        txn.buyer_email,
                        txn.tier,
                        True,
                        txn.total_amount_paid,
                        consent_at=txn.wallet_renewal_consent_at,
                    )
                except ValidationError:
                    WalletSubscription.objects.update_or_create(
                        wallet=locked,
                        tier=txn.tier,
                        defaults={
                            'enabled': False,
                            'authorised_price_paise': txn.total_amount_paid,
                            'next_due_at': period.expires_at,
                            'consent_at': txn.wallet_renewal_consent_at,
                            'message': 'Auto-renew could not start because this membership or its price changed. Review it before enabling renewal.',
                        },
                    )
        txn.wallet_renewal_processed_at = timezone.now()
        txn.save(update_fields=['wallet_renewal_processed_at'])
        return True


def pending_activations(limit=100):
    return list(
        Transaction.objects.filter(
            wallet_renewal_consent_at__isnull=False,
            wallet_renewal_processed_at__isnull=True,
            status='successful',
            captured_at__isnull=False,
        )
        .order_by('pk')
        .values_list('pk', flat=True)[:limit]
    )
