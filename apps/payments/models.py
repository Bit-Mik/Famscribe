"""Capture-confirmed transactions, finite memberships and idempotent gateway events."""

import uuid

from django.db import models


class Transaction(models.Model):
    """
    Records a single payment from a guest buyer to a creator for a tier.
    Supports split-payment tracking for platform revenue.
    """

    return_post = models.ForeignKey(
        'content.Post',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='entry_purchases',
    )
    payment_source = models.CharField(max_length=20, default='gateway', editable=False)
    wallet_renewal_consent_at = models.DateTimeField(null=True, blank=True, editable=False)
    wallet_renewal_processed_at = models.DateTimeField(null=True, blank=True, editable=False)

    # ── Transaction Status Choices ──────────────────────────────
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        SUCCESSFUL = 'successful', 'Successful'
        FAILED = 'failed', 'Failed'
        REFUNDED = 'refunded', 'Refunded'
        DISPUTED = 'disputed', 'Disputed'

    # ── Unique Reference ────────────────────────────────────────
    # Internal reference ID, separate from the gateway's transaction ID.
    reference_id = models.UUIDField(
        default=uuid.uuid4,
        editable=False,
        unique=True,
        db_index=True,
        help_text='Internal unique reference for this transaction.',
    )

    # ── Transaction Type ────────────────────────────────────────
    class TransactionType(models.TextChoices):
        PRODUCT = 'product', 'Product'
        MEMBERSHIP = 'membership', 'Membership'
        MESSAGING = 'messaging', 'Messaging'

    transaction_type = models.CharField(
        max_length=20,
        choices=TransactionType.choices,
        default=TransactionType.MEMBERSHIP,
        help_text='The type of earning: Product, Membership, or Messaging.',
    )

    # ── Relationships ───────────────────────────────────────────
    creator = models.ForeignKey(
        'accounts.Creator',
        on_delete=models.PROTECT,
        related_name='transactions',
        help_text='The creator receiving payment.',
    )
    tier = models.ForeignKey(
        'products.MembershipTier',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='transactions',
        help_text='Purchased membership tier; protected from deletion.',
    )
    product = models.ForeignKey(
        'products.DigitalProduct',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='transactions',
        help_text='Purchased product; protected from deletion.',
    )

    # ── Guest Buyer Details ─────────────────────────────────────
    # No User FK needed — guest checkout is the default flow.
    buyer_email = models.EmailField(
        help_text='Email of the guest buyer. Used for receipts and communication.',
    )

    # ── Financial Breakdown (all in paise) ──────────────────────
    # Invariant: total_amount_paid = platform_fee_taken + creator_earnings
    total_amount_paid = models.PositiveIntegerField(
        help_text='Total amount charged to the buyer, in paise.',
    )
    platform_fee_taken = models.PositiveIntegerField(
        help_text='Platform commission deducted, in paise.',
    )
    creator_earnings = models.PositiveIntegerField(
        help_text='Amount the creator receives after platform fee, in paise.',
    )

    # ── Payment Gateway ─────────────────────────────────────────
    gateway_transaction_id = models.CharField(
        max_length=255,
        blank=True,
        default='',
        db_index=True,
        help_text='Provider order ID used to reconcile capture (Razorpay order_XXXXXXXXX).',
    )

    message_body = models.TextField(blank=True)
    gateway_payment_id = models.CharField(max_length=100, blank=True, default='')
    captured_at = models.DateTimeField(null=True, blank=True)
    funds_reconciled = models.BooleanField(default=False, editable=False)
    is_test_payment = models.BooleanField(default=False, editable=False)
    refunded_amount = models.PositiveIntegerField(default=0)
    transferred_amount = models.PositiveIntegerField(default=0)
    item_title = models.CharField(max_length=255, blank=True)
    currency = models.CharField(max_length=3, default='INR')
    failure_reason = models.CharField(max_length=255, blank=True)

    # ── Status ──────────────────────────────────────────────────
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
        help_text='Current status of the payment.',
    )

    # ── Timestamps ──────────────────────────────────────────────
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Transaction'
        verbose_name_plural = 'Transactions'
        constraints = [
            models.UniqueConstraint(
                fields=['gateway_transaction_id'],
                condition=~models.Q(gateway_transaction_id=''),
                name='unique_gateway_order',
            ),
            models.UniqueConstraint(
                fields=['gateway_payment_id'],
                condition=~models.Q(gateway_payment_id=''),
                name='unique_gateway_payment',
            ),
            models.CheckConstraint(
                condition=models.Q(
                    total_amount_paid=models.F('platform_fee_taken') + models.F('creator_earnings')
                ),
                name='transaction_fee_split',
            ),
            models.CheckConstraint(
                condition=models.Q(refunded_amount__lte=models.F('total_amount_paid')),
                name='refund_lte_payment',
            ),
        ]
        indexes = [
            # Composite index for creator dashboard queries:
            # "Show me all successful transactions for this creator"
            models.Index(
                fields=['creator', 'status'],
                name='idx_creator_status',
            ),
            # Index for gateway reconciliation lookups
            models.Index(
                fields=['gateway_transaction_id'],
                name='idx_gateway_txn_id',
            ),
        ]

    def __str__(self):
        return (
            f'Txn {self.reference_id.hex[:8]} — '
            f'₹{self.total_amount_paid / 100:.2f} — '
            f'{self.get_status_display()}'
        )

    @property
    def total_display(self):
        """Human-readable total amount. Used in templates."""
        return f'₹{self.total_amount_paid / 100:,.2f}'

    @property
    def earnings_display(self):
        """Human-readable creator earnings. Used in templates."""
        return f'₹{self.creator_earnings / 100:,.2f}'

    @property
    def refund_display(self):
        return f'₹{self.refunded_amount / 100:,.2f}'


class MembershipPeriod(models.Model):
    transaction = models.OneToOneField(
        Transaction, on_delete=models.PROTECT, related_name='membership_period'
    )
    creator = models.ForeignKey('accounts.Creator', on_delete=models.PROTECT)
    tier = models.ForeignKey(
        'products.MembershipTier', on_delete=models.PROTECT, related_name='membership_periods'
    )
    buyer_email = models.EmailField(db_index=True)
    starts_at = models.DateTimeField()
    expires_at = models.DateTimeField(db_index=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    @property
    def access_status(self):
        from django.utils import timezone

        if self.revoked_at or self.transaction.status != Transaction.Status.SUCCESSFUL:
            return 'Ended'
        if self.expires_at <= timezone.now():
            return 'Expired'
        return 'Upcoming' if self.starts_at > timezone.now() else 'Active'

    class Meta:
        indexes = [
            models.Index(
                fields=['creator', 'buyer_email', 'expires_at'], name='membership_access_idx'
            )
        ]


class GatewayEvent(models.Model):
    event_id = models.CharField(max_length=255, unique=True)
    event_type = models.CharField(max_length=100)
    processed_at = models.DateTimeField(auto_now_add=True)


from apps.payments.wallet_models import (  # noqa: E402,F401
    Wallet,
    WalletAllocation,
    WalletEntry,
    WalletReview,
    WalletSubscription,
    WalletTopUp,
)
