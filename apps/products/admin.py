"""
Products Admin — Membership Tier Management
=============================================
Provides an admin interface for managing Membership Tiers.
The founder can:
- See all tiers grouped by creator with pricing
- Filter active/inactive tiers quickly
- Search by tier title or creator's username
"""

from django import forms
from django.contrib import admin
from django.core.exceptions import ValidationError

from apps.common.admin import ArchiveAdmin
from apps.common.utils import compress_image_to_webp
from apps.products.models import DigitalProduct, MembershipTier


@admin.register(MembershipTier)
class MembershipTierAdmin(ArchiveAdmin):
    """Admin configuration for the MembershipTier model."""

    # ── List View ───────────────────────────────────────────────
    list_display = (
        'title',
        'get_creator_username',
        'price_display',
        'is_active',
        'created_at',
    )
    list_filter = (
        'is_active',
        'created_at',
    )
    search_fields = (
        'title',
        'creator__slug',
        'creator__user__username',
    )
    list_editable = ('is_active',)  # Toggle active/inactive directly from list
    list_per_page = 25

    # ── Detail View ─────────────────────────────────────────────
    readonly_fields = ('created_at', 'updated_at')
    fieldsets = (
        (
            'Membership Details',
            {
                'fields': ('creator', 'title', 'description'),
            },
        ),
        (
            'Pricing',
            {
                'fields': ('price_in_paise',),
                'description': 'Price in paise (smallest currency unit). ₹499 = 49900.',
            },
        ),
        (
            'Status',
            {
                'fields': ('is_active',),
            },
        ),
        (
            'Timestamps',
            {
                'fields': ('created_at', 'updated_at'),
                'classes': ('collapse',),
            },
        ),
    )

    # ── Custom Columns ──────────────────────────────────────────
    @admin.display(description='Creator', ordering='creator__user__username')
    def get_creator_username(self, obj):
        return obj.creator.user.username

    @admin.display(description='Price')
    def price_display(self, obj):
        return obj.price_display


class DigitalProductAdminForm(forms.ModelForm):
    class Meta:
        model = DigitalProduct
        fields = '__all__'

    def clean(self):
        data = super().clean()
        for field in ('cover_image', 'preview_image'):
            image = data.get(field)
            if image and not getattr(image, '_committed', False):
                try:
                    data[field] = compress_image_to_webp(image)
                except ValidationError as error:
                    self.add_error(field, error)
        return data


@admin.register(DigitalProduct)
class DigitalProductAdmin(ArchiveAdmin):
    form = DigitalProductAdminForm
    list_display = (
        'title',
        'get_creator_username',
        'price_display',
        'is_active',
        'has_preview',
        'created_at',
    )
    list_filter = ('is_active', 'created_at')
    search_fields = ('title', 'creator__slug', 'creator__user__username')
    list_editable = ('is_active',)
    readonly_fields = ('created_at', 'updated_at')

    @admin.display(description='Creator', ordering='creator__user__username')
    def get_creator_username(self, obj):
        return obj.creator.user.username

    @admin.display(description='Has Preview', boolean=True)
    def has_preview(self, obj):
        return bool(obj.preview_image)
