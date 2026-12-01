from django.db import models
from django.utils.translation import gettext_lazy as _


class ChatThread(models.Model):
    """Direct conversation thread between a buyer/fan and a creator."""

    creator = models.ForeignKey(
        'accounts.Creator', on_delete=models.CASCADE, related_name='chat_threads'
    )
    buyer_email = models.EmailField(
        help_text=_('Email address of the buyer/fan participating in this chat.')
    )
    buyer_name = models.CharField(max_length=100, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['-updated_at']
        constraints = [
            models.UniqueConstraint(
                fields=['creator', 'buyer_email'], name='unique_creator_buyer_chat_thread'
            )
        ]

    def __str__(self):
        return f'Chat: {self.buyer_email} & {self.creator.user.username}'


class ChatMessage(models.Model):
    """Individual message within a ChatThread."""

    class Sender(models.TextChoices):
        BUYER = 'buyer', _('Buyer')
        CREATOR = 'creator', _('Creator')

    thread = models.ForeignKey(ChatThread, on_delete=models.CASCADE, related_name='messages')
    sender_type = models.CharField(max_length=10, choices=Sender.choices)
    body = models.TextField(help_text=_('Message text content.'))
    is_paid = models.BooleanField(
        default=False, help_text=_('True if cost-per-chat transaction was completed.')
    )
    transaction = models.OneToOneField(
        'payments.Transaction',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='chat_messages',
        help_text=_('Linked payment transaction for pay-per-message.'),
    )
    created_at = models.DateTimeField(auto_now_add=True)
    is_read = models.BooleanField(default=False)

    class Meta:
        ordering = ['created_at']
        indexes = [models.Index(fields=['thread', 'id'], name='chat_thread_message_idx')]

    def __str__(self):
        return f'[{self.sender_type}] {self.body[:30]}'
