"""
Accounts Models — Creator Profile & Authentication
===================================================
This module extends Django's built-in User model with a Creator profile
using a OneToOneField. Every user who signs up as a creator gets a
Creator instance linked to their Django User.

Key Design Decisions:
- We do NOT replace AUTH_USER_MODEL. We extend via OneToOne. This keeps
  Django admin, auth backends, and third-party packages working cleanly.
- `kyc_status` is defined here (not in the kyc app) because it's a
  fundamental property of a Creator that gates payment functionality.
  The kyc app will own the *process*, but the *status* lives on the entity.
- `slug` enables clean creator profile URLs: /creator/<slug>/
- `payment_gateway_account_id` stores the connected account ID from
  Razorpay/Stripe for split payments.
"""

import uuid
from django.conf import settings
from django.utils import timezone
from apps.common.utils import validate_kyc_file
from django.db import models
from django.utils.text import slugify


class Creator(models.Model):
    """
    A Creator is a user who publishes membership tiers and receives payments.
    Linked 1:1 with Django's built-in User model.
    """

    # ── KYC Status Choices ──────────────────────────────────────
    # Defined here because KYC status is an intrinsic property of the
    # Creator entity. The `kyc` app will manage the verification *workflow*,
    # but the result (status) lives on the Creator for easy querying.
    class KycStatus(models.TextChoices):
        PENDING = 'pending', 'Pending Verification'
        VERIFIED = 'verified', 'Verified'
        REJECTED = 'rejected', 'Rejected'

    # ── Relationships ───────────────────────────────────────────
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='creator_profile',
        help_text='The Django User this creator profile belongs to.',
    )

    # ── Profile Fields ──────────────────────────────────────────
    slug = models.SlugField(
        max_length=100,
        unique=True,
        db_index=True,
        help_text='URL-safe identifier for the creator profile page. e.g., /creator/john-doe/',
    )
    bio = models.TextField(
        blank=True,
        default='',
        help_text='Short biography displayed on the creator\'s public profile.',
    )
    profile_picture = models.ImageField(
        upload_to='creators/profiles/',
        blank=True,
        null=True,
        help_text='Circular avatar for the creator profile.'
    )
    banner_image = models.ImageField(
        upload_to='creators/banners/',
        blank=True,
        null=True,
        help_text='Banner image displayed at the top of the profile.'
    )

    # ── Social Media Links ──────────────────────────────────────
    twitter_url = models.URLField(blank=True, default='', help_text='Link to your X (Twitter) profile')
    instagram_url = models.URLField(blank=True, default='', help_text='Link to your Instagram profile')
    youtube_url = models.URLField(blank=True, default='', help_text='Link to your YouTube channel')
    website_url = models.URLField(blank=True, default='', help_text='Link to your personal website')

    # ── Payment Gateway Integration ─────────────────────────────
    payment_gateway_account_id = models.CharField(
        max_length=255,
        blank=True,
        default='',
        help_text='Connected account ID from the payment gateway (e.g., Razorpay route account).',
    )

    # ── KYC Status ──────────────────────────────────────────────
    kyc_status = models.CharField(
        max_length=20,
        choices=KycStatus.choices,
        default=KycStatus.PENDING,
        db_index=True,
        help_text='KYC verification status. Managed by the kyc app in Phase 2.',
    )
    
    # ── KYC Documents (Manual Review) ───────────────────────────
    kyc_id_type = models.CharField(max_length=50, blank=True, null=True, help_text='Type of ID submitted (e.g. aadhaar, pan)')
    kyc_id_number = models.CharField(max_length=100, blank=True, null=True, help_text='ID Document Number')
    kyc_id_document = models.FileField(upload_to='creators/kyc_docs/', validators=[validate_kyc_file], blank=True, null=True, help_text='Uploaded ID Document')

    # ── Chat & Direct Messaging Settings ────────────────────────
    is_chat_enabled = models.BooleanField(
        default=True,
        help_text='Whether buyers can initiate direct messages with this creator.'
    )
    chat_price_in_paise = models.PositiveIntegerField(
        default=0,
        help_text='Cost per message in paise. 0 = free direct messaging.'
    )

    signup_pending = models.BooleanField(default=False, editable=False)
    closed_at = models.DateTimeField(null=True, blank=True, editable=False)
    lock_version = models.PositiveIntegerField(default=0)

    # ── Timestamps ──────────────────────────────────────────────
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Creator'
        verbose_name_plural = 'Creators'

    def __str__(self):
        return f'{self.user.get_full_name() or self.user.username} (@{self.slug})'

    def save(self, *args, **kwargs):
        """Auto-generate slug from username if not explicitly set."""
        if not self.slug:
            self.slug = slugify(self.user.username)
        super().save(*args, **kwargs)

    @property
    def is_kyc_verified(self):
        """Quick check used by payment guards."""
        return self.kyc_status == self.KycStatus.VERIFIED

    @property
    def chat_price_in_inr(self) -> float:
        return self.chat_price_in_paise / 100.0

    @property
    def chat_price_display(self) -> str:
        if self.chat_price_in_paise == 0:
            return 'Free'
        return f"₹{self.chat_price_in_inr:,.2f}"


class BankAccount(models.Model):
    """
    Stores the creator's bank account details for payouts.
    """
    creator = models.OneToOneField(
        Creator,
        on_delete=models.CASCADE,
        related_name='bank_account',
        help_text='The creator this bank account belongs to.'
    )
    account_holder_name = models.CharField(max_length=255)
    account_number = models.CharField(max_length=100)
    ifsc_code = models.CharField(max_length=20)
    is_verified = models.BooleanField(
        default=False,
        help_text='True if verified via Penny Drop / Fund Account Validation.'
    )
    
    contact_id = models.CharField(max_length=100, blank=True)
    fund_account_id = models.CharField(max_length=100, blank=True)
    validation_id = models.CharField(max_length=100, blank=True)
    verification_error = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Bank Account'
        verbose_name_plural = 'Bank Accounts'

    def __str__(self):
        return f"{self.account_holder_name} - {self.account_number[-4:] if len(self.account_number) > 4 else self.account_number}"


class BuyerIdentity(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True)
    verified_at = models.DateTimeField(null=True)


class MagicLink(models.Model):
    token_digest = models.CharField(max_length=64, unique=True)
    email = models.EmailField()
    purpose = models.CharField(max_length=20, default='buyer')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True)
    expires_at = models.DateTimeField(db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    used_at = models.DateTimeField(null=True)
