"""
Products Admin — Membership Tier Management
=============================================
Provides an admin interface for managing Membership Tiers.
The founder can:
- See all tiers grouped by creator with pricing
- Filter active/inactive tiers quickly
- Search by tier title or creator's username
"""

from django.contrib import admin

from apps.common.admin import ArchiveAdmin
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


@admin.register(DigitalProduct)
class DigitalProductAdmin(ArchiveAdmin):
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
