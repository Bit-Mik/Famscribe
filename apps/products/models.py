"""
Products Models — Membership Tiers
====================================
This module defines the MembershipTier model, which represents a
purchasable subscription tier created by a Creator.

Key Design Decisions:
- `price_in_paise` uses PositiveIntegerField (not DecimalField) to avoid
  floating-point arithmetic issues. All currency is stored in the smallest
  unit (paise for INR, cents for USD). Conversion to rupees/dollars happens
  only at the display layer.
- Each tier belongs to exactly one Creator (ForeignKey).
- `is_active` allows creators to soft-hide tiers without deleting them,
  preserving historical transaction references.
- Ordering by price ascending makes it natural to display tiers in a
  "good → better → best" progression.
"""

from django.core.exceptions import ValidationError
from django.db import models

from apps.common.utils import validate_price, validate_product_file


class MembershipTier(models.Model):
    """
    A purchasable membership tier offered by a Creator.
    Example: "Bronze Fan" — ₹99/month, "Gold Supporter" — ₹499/month.
    """

    # ── Relationships ───────────────────────────────────────────
    creator = models.ForeignKey(
        'accounts.Creator',
        on_delete=models.CASCADE,
        related_name='tiers',
        help_text='The creator who owns this membership tier.',
    )

    # ── Tier Details ────────────────────────────────────────────
    title = models.CharField(
        max_length=150,
        help_text='Display name of the tier. e.g., "Gold Supporter".',
    )
    description = models.TextField(
        blank=True,
        default='',
        help_text='What the supporter gets at this tier level.',
    )
    benefits = models.TextField(
        blank=True,
        help_text='Enter each benefit on a new line',
    )
    cover_image = models.ImageField(
        upload_to='tier_covers/',
        blank=True,
        null=True,
        help_text='16:9 aspect ratio recommended.',
    )

    # ── Pricing ─────────────────────────────────────────────────
    # Stored in paise (1 INR = 100 paise) to avoid float math.
    # Example: ₹499 is stored as 49900.
    price_in_paise = models.PositiveIntegerField(
        validators=[validate_price],
        default=0,
        help_text='Tier price in paise (smallest currency unit). ₹499 = 49900. Use 0 for free tier.',
    )

    # ── Status ──────────────────────────────────────────────────
    is_active = models.BooleanField(
        default=True,
        db_index=True,
        help_text='Inactive tiers are hidden from the storefront but preserved for history.',
    )

    active_slot = models.PositiveSmallIntegerField(null=True, blank=True)

    # ── Timestamps ──────────────────────────────────────────────
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['price_in_paise']
        verbose_name = 'Membership Tier'
        verbose_name_plural = 'Membership Tiers'
        # A creator shouldn't have two tiers with the exact same title.
        constraints = [
            models.UniqueConstraint(
                fields=['creator', 'title'],
                name='unique_tier_per_creator',
            ),
            models.UniqueConstraint(
                fields=['creator', 'active_slot'],
                condition=models.Q(is_active=True),
                name='unique_active_tier_slot',
            ),
            models.CheckConstraint(
                condition=models.Q(is_active=False)
                | models.Q(active_slot__isnull=False, active_slot__gte=1, active_slot__lte=4),
                name='active_tier_has_slot',
            ),
            models.CheckConstraint(
                condition=models.Q(is_active=False)
                | models.Q(price_in_paise=0)
                | models.Q(price_in_paise__gte=1000),
                name='tier_minimum_price',
            ),
        ]

    def clean(self):
        super().clean()
        validate_price(self.price_in_paise)
        if (
            self.creator_id
            and self.is_active
            and MembershipTier.objects.filter(creator_id=self.creator_id, is_active=True)
            .exclude(pk=self.pk)
            .count()
            >= 4
        ):
            raise ValidationError('Maximum of 4 active tiers allowed.')

    def save(self, *args, **kwargs):
        from apps.common.security import creator_write_lock

        with creator_write_lock(self.creator_id):
            self.clean()
            if self.is_active:
                used = set(
                    MembershipTier.objects.filter(creator_id=self.creator_id, is_active=True)
                    .exclude(pk=self.pk)
                    .values_list('active_slot', flat=True)
                )
                self.active_slot = next((slot for slot in range(1, 5) if slot not in used), None)
                if self.active_slot is None:
                    raise ValidationError('Maximum of 4 active tiers allowed.')
            else:
                self.active_slot = None
            if kwargs.get('update_fields'):
                kwargs['update_fields'] = set(kwargs['update_fields']) | {'active_slot'}
            super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.title} — ₹{self.price_in_paise / 100:.2f}'

    @property
    def price_display(self):
        """Human-readable price string with currency symbol. Used in templates."""
        return f'₹{self.price_in_paise / 100:,.2f}'

    @property
    def price_amount(self):
        """Numeric price string without currency symbol. For JS/dynamic contexts."""
        return f'{self.price_in_paise / 100:,.2f}'

    @property
    def price_in_inr(self):
        from decimal import Decimal

        return Decimal(self.price_in_paise) / 100


class DigitalProduct(models.Model):
    """
    A one-off digital download (PDF, video, zip) sold by a Creator.
    """

    creator = models.ForeignKey(
        'accounts.Creator',
        on_delete=models.CASCADE,
        related_name='products',
        help_text='The creator who owns this product.',
    )
    title = models.CharField(max_length=150)
    description = models.TextField(blank=True, default='')
    cover_image = models.ImageField(
        upload_to='product_covers/', blank=True, null=True, help_text='Always visible to everyone.'
    )
    preview_image = models.ImageField(
        upload_to='product_previews/',
        blank=True,
        null=True,
        help_text='Blurred out until purchased. Shows clearly to buyers.',
    )
    digital_file = models.FileField(
        upload_to='digital_products/',
        validators=[validate_product_file],
        help_text='The file buyers will download (PDF, Image, Zip, Video, etc).',
    )

    price_in_paise = models.PositiveIntegerField(
        validators=[validate_price], default=0, help_text='Price in paise. Use 0 for free products.'
    )
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Digital Product'
        verbose_name_plural = 'Digital Products'
        constraints = [
            models.CheckConstraint(
                condition=models.Q(is_active=False)
                | models.Q(price_in_paise=0)
                | models.Q(price_in_paise__gte=1000),
                name='product_minimum_price',
            )
        ]

    def __str__(self):
        return f'{self.title} — ₹{self.price_in_paise / 100:.2f}'

    @property
    def price_display(self):
        return f'₹{self.price_in_paise / 100:,.2f}'

    @property
    def price_amount(self):
        return f'{self.price_in_paise / 100:,.2f}'

    @property
    def price_in_inr(self):
        from decimal import Decimal

        return Decimal(self.price_in_paise) / 100
