"""
Accounts Admin — Creator Profile Management
=============================================
Provides a polished admin interface for managing Creator profiles.
The founder can use this as an operational dashboard to:
- View all creators and their KYC status at a glance
- Filter by verification status to prioritize reviews
- Search by username, email, or slug for quick lookups
"""

from django.contrib import admin
from django import forms
from django.contrib.auth.models import User
from django.contrib.auth.admin import UserAdmin
from django.utils.html import format_html

from apps.accounts.models import Creator, BankAccount


class BankAccountInline(admin.StackedInline):
    model = BankAccount
    can_delete = False
    verbose_name_plural = 'Bank Account Details'
    fk_name = 'creator'
    extra = 0
    fields = ('account_holder_name', 'account_number', 'ifsc_code', 'is_verified', 'fund_account_id', 'validation_id', 'verification_error')
    readonly_fields = fields
    def has_add_permission(self, request, obj=None):
        return False


class CreatorReviewForm(forms.ModelForm):
    class Meta:
        model = Creator
        fields = '__all__'
    def clean(self):
        values = super().clean()
        if values.get('kyc_status') == Creator.KycStatus.VERIFIED and not all(values.get(field) for field in ('kyc_id_document', 'kyc_id_number', 'kyc_id_type')):
            raise forms.ValidationError('Review an uploaded identity document before marking this creator verified.')
        return values

@admin.register(Creator)
class CreatorAdmin(admin.ModelAdmin):
    """Admin configuration for the Creator model."""

    form = CreatorReviewForm
    def has_delete_permission(self, request, obj=None):
        return False

    # ── List View ───────────────────────────────────────────────
    list_display = (
        'get_username',
        'slug',
        'kyc_status',
        'has_kyc_document',
        'payment_gateway_account_id',
        'created_at',
    )
    list_editable = (
        'kyc_status',
    )
    list_filter = (
        'kyc_status',
        'created_at',
    )
    search_fields = (
        'user__username',
        'user__email',
        'user__first_name',
        'user__last_name',
        'slug',
    )
    list_per_page = 25
    inlines = (BankAccountInline,)

    # ── Detail View ─────────────────────────────────────────────
    readonly_fields = ('user', 'closed_at', 'signup_pending', 'payment_gateway_account_id', 'created_at', 'updated_at', 'kyc_document_preview')
    fieldsets = (
        ('Profile', {
            'fields': ('user', 'slug', 'bio'),
        }),
        ('KYC Verification (Manual Review)', {
            'fields': ('kyc_status', 'kyc_id_type', 'kyc_id_number', 'kyc_id_document', 'kyc_document_preview'),
            'description': 'Review the uploaded documents and change KYC status to "Verified" or "Rejected".',
        }),
        ('Payment Gateway', {
            'fields': ('payment_gateway_account_id',),
            'description': 'Connected account ID from Razorpay/Stripe for split payments.',
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',),
        }),
    )

    # ── Custom Columns ──────────────────────────────────────────
    @admin.display(description='Username', ordering='user__username')
    def get_username(self, obj):
        return obj.user.username

    @admin.display(description='Has Document', boolean=True)
    def has_kyc_document(self, obj):
        return bool(obj.kyc_id_document)

    @admin.display(description='Document Preview')
    def kyc_document_preview(self, obj):
        if obj.kyc_id_document:
            url = obj.kyc_id_document.url
            if url.lower().endswith(('.png', '.jpg', '.jpeg')):
                return format_html('<a href="{0}" target="_blank"><img src="{0}" style="max-height: 200px; border-radius: 8px; border: 1px solid #ccc;" /></a>', url)
            return format_html('<a href="{0}" target="_blank" class="button">View Uploaded Document</a>', url)
        return "No document uploaded."


# Preserve creator relationships and audit history through account closure.
admin.site.unregister(User)
@admin.register(User)
class PreservingUserAdmin(UserAdmin):
    def has_delete_permission(self, request, obj=None):
        return False
