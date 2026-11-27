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

from django import forms
from django.contrib import admin, messages
from django.db import transaction
from django.template.response import TemplateResponse
from django.utils.html import format_html

from apps.accounts.models import CreatorAction
from apps.common.admin import ReadOnlyLedgerAdmin
from apps.payments.models import (
    Transaction,
    Wallet,
    WalletAllocation,
    WalletEntry,
    WalletReview,
    WalletSubscription,
    WalletTopUp,
)


@admin.register(Transaction)
class TransactionAdmin(ReadOnlyLedgerAdmin):
    """Admin configuration for the Transaction model."""

    actions = ['refund_wallet_purchase']

    @admin.action(description='Refund selected wallet purchases', permissions=['change'])
    def refund_wallet_purchase(self, request, queryset):
        eligible = list(queryset.order_by('creator_id', 'pk')[:26])
        if len(eligible) > 25 or any(
            t.payment_source != 'wallet' or t.status != 'successful' for t in eligible
        ):
            self.message_user(
                request,
                'Select up to 25 confirmed wallet purchases. Gateway refunds require provider operations.',
                messages.ERROR,
            )
            return
        reason = request.POST.get('reason', '').strip()
        if request.POST.get('confirm') == 'yes' and 1 <= len(reason) <= 1000:
            from apps.payments.services import record_refund

            # Each refund holds one wallet then one creator. A batch-wide transaction
            # would retain locks in selection order and deadlock competing batches.
            for txn in eligible:
                with transaction.atomic():
                    record_refund(txn, txn.total_amount_paid)
                    CreatorAction.objects.create(
                        creator=txn.creator,
                        operator=request.user,
                        action='wallet_refund',
                        reason=f'{txn.reference_id}: {reason}'[:1000],
                    )
            self.message_user(
                request,
                'Wallet purchases refunded and access ended. No provider operation was performed.',
            )
            return
        return TemplateResponse(
            request,
            'admin/wallet_refund.html',
            {
                **self.admin_site.each_context(request),
                'items': eligible,
                'opts': self.model._meta,
                'error': 'Enter a reason.' if request.POST.get('confirm') else '',
            },
        )

    # ── List View ───────────────────────────────────────────────
    list_display = (
        'short_reference',
        'get_creator_username',
        'buyer_email',
        'transaction_type',
        'total_display',
        'is_test_payment',
        'earnings_display',
        'colored_status',
        'created_at',
    )
    list_filter = (
        'status',
        'payment_source',
        'is_test_payment',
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
        (
            'Transaction Reference',
            {
                'fields': ('reference_id', 'payment_source', 'gateway_transaction_id', 'status'),
            },
        ),
        (
            'Parties',
            {
                'fields': ('creator', 'transaction_type', 'tier', 'product', 'buyer_email'),
            },
        ),
        (
            'Financial Breakdown (in paise)',
            {
                'fields': ('total_amount_paid', 'platform_fee_taken', 'creator_earnings'),
                'description': 'All amounts are in paise. Invariant: total = fee + earnings.',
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
            'pending': '#f59e0b',  # Amber
            'successful': '#10b981',  # Green
            'failed': '#ef4444',  # Red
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


class WalletReviewForm(forms.ModelForm):
    reason = forms.CharField(
        max_length=1000, label='Reason for wallet review decision', widget=forms.Textarea
    )

    class Meta:
        model = Wallet
        fields = ['frozen']


@admin.register(Wallet)
class WalletAdmin(ReadOnlyLedgerAdmin):
    form = WalletReviewForm
    list_display = ('buyer', 'balance_paise', 'frozen', 'is_demo')
    fields = ('buyer', 'balance_paise', 'is_demo', 'frozen', 'reason')

    def get_readonly_fields(self, request, obj=None):
        return ('buyer', 'balance_paise', 'is_demo')

    def save_model(self, request, obj, form, change):
        from apps.payments.wallet import wallet_lock

        with wallet_lock(obj) as locked:
            locked.frozen = form.cleaned_data['frozen']
            locked.save(update_fields=['frozen'])
            WalletReview.objects.create(
                wallet=locked,
                operator=request.user,
                frozen=locked.frozen,
                reason=form.cleaned_data['reason'],
            )


@admin.register(WalletEntry, WalletTopUp, WalletSubscription, WalletReview, WalletAllocation)
class WalletLedgerAdmin(ReadOnlyLedgerAdmin):
    pass
