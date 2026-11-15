from django.contrib import admin

from apps.analytics.models import Payout
from apps.common.admin import ReadOnlyLedgerAdmin


@admin.register(Payout)
class PayoutAdmin(ReadOnlyLedgerAdmin):
    list_display = ('id', 'creator', 'amount_display', 'status', 'requested_at', 'completed_at')
    list_filter = ('status', 'requested_at')
    search_fields = ('creator__user__username', 'creator__slug', 'razorpay_payout_id')
    readonly_fields = ('requested_at',)
