import uuid

from django.db import models
from django.utils.translation import gettext_lazy as _


class Payout(models.Model):
    """Tracks creator withdrawal requests and disbursements."""

    class Status(models.TextChoices):
        REQUESTED = 'requested', _('Requested')
        PROCESSING = 'processing', _('Processing')
        COMPLETED = 'completed', _('Completed')
        FAILED = 'failed', _('Failed')

    creator = models.ForeignKey(
        'accounts.Creator', on_delete=models.PROTECT, related_name='payouts'
    )
    amount_in_paise = models.PositiveIntegerField(
        help_text=_('Payout amount in smallest currency unit (paise).')
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.REQUESTED)
    razorpay_payout_id = models.CharField(max_length=255, blank=True, default='')
    reference_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    fund_account_id = models.CharField(max_length=100, blank=True)
    failure_reason = models.CharField(max_length=255, blank=True)
    requested_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True, default='')

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['razorpay_payout_id'],
                condition=~models.Q(razorpay_payout_id=''),
                name='unique_provider_payout',
            )
        ]
        ordering = ['-requested_at']
        verbose_name = _('Payout')
        verbose_name_plural = _('Payouts')

    def __str__(self):
        return f'Payout #{self.id} — {self.creator.user.username} ({self.amount_display}) [{self.status}]'

    @property
    def amount_in_inr(self) -> float:
        return self.amount_in_paise / 100.0

    @property
    def amount_display(self) -> str:
        return f'₹{self.amount_in_inr:,.2f}'
