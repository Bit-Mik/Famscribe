import uuid

from django.db import models


class Wallet(models.Model):
    buyer = models.OneToOneField(
        'accounts.BuyerIdentity', on_delete=models.PROTECT, related_name='wallet'
    )
    balance_paise = models.BigIntegerField(default=0, editable=False)
    revision = models.PositiveIntegerField(default=0, editable=False)
    is_demo = models.BooleanField(default=False, editable=False)
    frozen = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def available_display(self):
        return f'₹{max(0, self.balance_paise) / 100:,.2f}'


class WalletTopUp(models.Model):
    reference = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    wallet = models.ForeignKey(Wallet, on_delete=models.PROTECT, related_name='topups')
    request_key = models.UUIDField()
    amount_paise = models.PositiveIntegerField()
    order_id = models.CharField(max_length=255, blank=True, default='')
    payment_id = models.CharField(max_length=100, blank=True, default='')
    status = models.CharField(max_length=20, default='pending')
    credited_paise = models.PositiveIntegerField(default=0, editable=False)
    refunded_paise = models.PositiveIntegerField(default=0, editable=False)
    captured_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['wallet', 'request_key'], name='wallet_topup_request'),
            models.UniqueConstraint(
                fields=['order_id'], condition=~models.Q(order_id=''), name='wallet_order_unique'
            ),
            models.UniqueConstraint(
                fields=['payment_id'],
                condition=~models.Q(payment_id=''),
                name='wallet_payment_unique',
            ),
        ]

    @property
    def amount_display(self):
        return f'₹{self.amount_paise / 100:,.2f}'


class WalletEntry(models.Model):
    wallet = models.ForeignKey(Wallet, on_delete=models.PROTECT, related_name='entries')
    amount_paise = models.BigIntegerField()
    balance_after = models.BigIntegerField()
    event_key = models.CharField(max_length=200)
    description = models.CharField(max_length=255)
    purchase = models.ForeignKey(
        'payments.Transaction',
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name='wallet_entries',
    )
    topup = models.ForeignKey(WalletTopUp, null=True, blank=True, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-pk']
        constraints = [
            models.UniqueConstraint(fields=['wallet', 'event_key'], name='wallet_event_unique'),
            models.CheckConstraint(
                condition=~models.Q(amount_paise=0), name='wallet_entry_nonzero'
            ),
        ]

    @property
    def amount_display(self):
        return f'{"+" if self.amount_paise > 0 else "−"}₹{abs(self.amount_paise) / 100:,.2f}'


class WalletSubscription(models.Model):
    wallet = models.ForeignKey(Wallet, on_delete=models.PROTECT, related_name='subscriptions')
    tier = models.ForeignKey('products.MembershipTier', on_delete=models.PROTECT)
    enabled = models.BooleanField(default=False)
    authorised_price_paise = models.PositiveIntegerField()
    next_due_at = models.DateTimeField()
    consent_at = models.DateTimeField()
    message = models.CharField(max_length=255, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['wallet', 'tier'], name='wallet_tier_subscription')
        ]

    @property
    def price_display(self):
        return f'₹{self.authorised_price_paise / 100:,.2f}'


class WalletReview(models.Model):
    wallet = models.ForeignKey(Wallet, on_delete=models.PROTECT, related_name='reviews')
    operator = models.ForeignKey('auth.User', null=True, on_delete=models.SET_NULL)
    frozen = models.BooleanField()
    reason = models.TextField(max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)


class WalletAllocation(models.Model):
    purchase = models.ForeignKey(
        'payments.Transaction', on_delete=models.PROTECT, related_name='wallet_allocations'
    )
    topup = models.ForeignKey(WalletTopUp, on_delete=models.PROTECT, related_name='allocations')
    amount_paise = models.PositiveIntegerField()
