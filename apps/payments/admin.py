"""
Payments Admin — Transaction Operations Dashboard
===================================================
Provides a comprehensive admin interface for monitoring payments.
The founder can:
- View all transactions with financial breakdowns at a glance
- Filter by status (pending/successful/failed) for ops triage
- Search by buyer email or gateway transaction ID for support queries
- See color-coded status for quick visual scanning
"""

from django.contrib import admin
from apps.common.admin import ReadOnlyLedgerAdmin
from django.utils.html import format_html

from apps.payments.models import Transaction


@admin.register(Transaction)
class TransactionAdmin(ReadOnlyLedgerAdmin):
    """Admin configuration for the Transaction model."""

    # ── List View ───────────────────────────────────────────────
    list_display = (
        'short_reference',
        'get_creator_username',
        'buyer_email',
        'transaction_type',
        'total_display',
        'earnings_display',
        'colored_status',
        'created_at',
    )
    list_filter = (
        'status',
        'transaction_type',
        'created_at',
    )
    search_fields = (
        'buyer_email',
        'gateway_transaction_id',
        'reference_id',
        'creator__slug',
        'creator__user__username',
    )
    list_per_page = 25
    date_hierarchy = 'created_at'  # Date drill-down navigation at the top

    # ── Detail View ─────────────────────────────────────────────
    readonly_fields = (
        'reference_id',
        'gateway_transaction_id',
        'created_at',
        'updated_at',
    )
    fieldsets = (
        ('Transaction Reference', {
            'fields': ('reference_id', 'gateway_transaction_id', 'status'),
        }),
        ('Parties', {
            'fields': ('creator', 'transaction_type', 'tier', 'product', 'buyer_email'),
        }),
        ('Financial Breakdown (in paise)', {
            'fields': ('total_amount_paid', 'platform_fee_taken', 'creator_earnings'),
            'description': 'All amounts are in paise. Invariant: total = fee + earnings.',
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',),
        }),
    )

    # ── Custom Columns ──────────────────────────────────────────
    @admin.display(description='Ref ID')
    def short_reference(self, obj):
        """Show first 8 chars of UUID for readability."""
        return obj.reference_id.hex[:8].upper()

    @admin.display(description='Creator', ordering='creator__user__username')
    def get_creator_username(self, obj):
        return obj.creator.user.username

    @admin.display(description='Total')
    def total_display(self, obj):
        return obj.total_display

    @admin.display(description='Creator Earnings')
    def earnings_display(self, obj):
        return obj.earnings_display

    @admin.display(description='Status', ordering='status')
    def colored_status(self, obj):
        """Color-coded status badge for quick visual scanning."""
        colors = {
            'pending': '#f59e0b',     # Amber
            'successful': '#10b981',  # Green
            'failed': '#ef4444',      # Red
        }
        color = colors.get(obj.status, '#6b7280')
        return format_html(
            '<span style="color: {}; font-weight: bold;">●</span> {}',
            color,
            obj.get_status_display(),
        )

    # ── Permissions ─────────────────────────────────────────────
    def has_add_permission(self, request):
        """Transactions should only be created by the service layer, not manually."""
        return False

    def has_delete_permission(self, request, obj=None):
        """Financial records should never be deleted. Mark as failed instead."""
        return False
