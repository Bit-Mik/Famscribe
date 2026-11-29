import uuid

from django.db import models


class RateLimitCounter(models.Model):
    key = models.CharField(max_length=64, unique=True)
    count = models.PositiveIntegerField(default=0)
    expires_at = models.DateTimeField(db_index=True)


class SupportTicket(models.Model):
    class Status(models.TextChoices):
        OPEN = 'open', 'Open'
        REVIEWING = 'reviewing', 'Being reviewed'
        RESOLVED = 'resolved', 'Resolved'

    reference = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    buyer = models.ForeignKey(
        'accounts.BuyerIdentity', on_delete=models.PROTECT, related_name='support_tickets'
    )
    purchase = models.ForeignKey(
        'payments.Transaction',
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name='support_tickets',
    )
    subject = models.CharField(max_length=150)
    message = models.TextField(max_length=4000)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    response = models.TextField(blank=True, max_length=4000)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.reference} — {self.subject}'


class SupportMessage(models.Model):
    ticket = models.ForeignKey(SupportTicket, on_delete=models.PROTECT, related_name='conversation')
    sender = models.CharField(
        max_length=10, choices=[('member', 'Member'), ('staff', 'Famscribe team')]
    )
    operator = models.ForeignKey('auth.User', null=True, blank=True, on_delete=models.SET_NULL)
    body = models.TextField(max_length=4000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['pk']


class R2BucketBudget(models.Model):
    bucket = models.CharField(max_length=512)
    verified_empty = models.BooleanField(default=False)
    stored_bytes = models.PositiveBigIntegerField(default=0)
    operations_by_day = models.JSONField(default=dict)


class R2StoredObject(models.Model):
    key = models.CharField(max_length=1024, primary_key=True)
    size = models.PositiveBigIntegerField()
    confirmed = models.BooleanField(default=False)
