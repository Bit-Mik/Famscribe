"""
Accounts Admin — Creator Profile Management
=============================================
Provides a polished admin interface for managing Creator profiles.
The founder can use this as an operational dashboard to:
- View all creators and their KYC status at a glance
- Filter by verification status to prioritize reviews
- Search by username, email, or slug for quick lookups
"""

from django import forms
from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import redirect
from django.utils.html import format_html

from apps.accounts.models import BankAccount, BankReview, Creator, CreatorAction
from apps.common.admin import ReadOnlyLedgerAdmin


class BankAccountInline(admin.StackedInline):
    model = BankAccount
    can_delete = False
    verbose_name_plural = 'Bank Account Details'
    fk_name = 'creator'
    extra = 0
    show_change_link = True
    fields = (
        'account_holder_name',
        'bank_name',
        'account_type',
        'branch_name',
        'account_number',
        'ifsc_code',
        'review_status',
        'review_reason',
        'reviewed_at',
        'reviewed_by',
        'is_verified',
        'fund_account_id',
        'validation_id',
        'verification_error',
    )
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False


class BankReviewForm(forms.ModelForm):
    review_revision = forms.IntegerField(widget=forms.HiddenInput)

    class Meta:
        model = BankAccount
        fields = ['review_status', 'review_reason']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['review_revision'].initial = self.instance.revision
        self.fields['review_reason'].label = 'Message to the creator'
        self.fields[
            'review_reason'
        ].help_text = (
            'Required when rejecting details. The creator sees this message on their payouts page.'
        )

    def clean(self):
        data = super().clean()
        if (
            data.get('review_status') == 'rejected'
            and not (data.get('review_reason') or '').strip()
        ):
            self.add_error('review_reason', 'Explain why these bank details need changes.')
        if self.instance.pk:
            current = BankAccount.objects.get(pk=self.instance.pk)
            if data.get('review_revision') != current.revision:
                raise ValidationError(
                    'The creator changed these bank details. Reload this page before reviewing them.'
                )
        return data


@admin.register(BankAccount)
class BankAccountAdmin(admin.ModelAdmin):
    form = BankReviewForm
    list_display = ('creator', 'review_status', 'is_verified', 'revision', 'reviewed_at')
    list_filter = ('review_status', 'is_verified')
    search_fields = ('creator__user__username', 'creator__user__email', 'account_holder_name')
    readonly_fields = (
        'creator',
        'account_holder_name',
        'bank_name',
        'account_type',
        'branch_name',
        'account_number',
        'ifsc_code',
        'revision',
        'is_verified',
        'contact_id',
        'fund_account_id',
        'validation_id',
        'verification_error',
        'reviewed_at',
        'reviewed_by',
        'created_at',
        'updated_at',
    )
    fields = (*readonly_fields, 'review_status', 'review_reason', 'review_revision')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return (
            request.user.is_active
            and request.user.is_staff
            and request.user.has_perm('accounts.review_bankaccount')
        )

    def has_view_permission(self, request, obj=None):
        return self.has_change_permission(request, obj) or super().has_view_permission(request, obj)

    def save_model(self, request, obj, form, change):
        from apps.accounts.services import review_bank_account

        review_bank_account(
            obj.pk,
            request.user,
            form.cleaned_data['review_status'],
            form.cleaned_data.get('review_reason', ''),
            expected_revision=form.cleaned_data['review_revision'],
        )

    def changeform_view(self, request, object_id=None, form_url='', extra_context=None):
        try:
            return super().changeform_view(request, object_id, form_url, extra_context)
        except ValidationError as error:
            messages.error(request, '; '.join(error.messages))
            return redirect(request.path)


@admin.register(BankReview)
class BankReviewAdmin(ReadOnlyLedgerAdmin):
    list_display = ('bank_account', 'revision', 'decision', 'reviewer', 'created_at')
    list_filter = ('decision',)


class CreatorReviewForm(forms.ModelForm):
    review_identity_revision = forms.IntegerField(widget=forms.HiddenInput)
    account_action = forms.ChoiceField(
        required=False,
        choices=[
            ('', 'Keep current account state'),
            ('suspend', 'Suspend publishing and payments'),
            ('resume', 'Restore publishing and payments'),
        ],
    )
    action_reason = forms.CharField(required=False, max_length=1000, widget=forms.Textarea)

    class Meta:
        model = Creator
        fields = ['slug', 'bio', 'kyc_status', 'kyc_review_reason']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['review_identity_revision'].initial = self.instance.identity_revision

    def clean(self):
        values = super().clean()
        if self.instance.pk and Creator.objects.get(
            pk=self.instance.pk
        ).identity_revision != values.get('review_identity_revision'):
            raise forms.ValidationError(
                'The creator submitted new identity details. Reload before reviewing them.'
            )
        if values.get('kyc_status') == Creator.KycStatus.VERIFIED and not all(
            values.get(field, getattr(self.instance, field))
            for field in ('kyc_id_document', 'kyc_id_number', 'kyc_id_type')
        ):
            raise forms.ValidationError(
                'Review an uploaded identity document before marking this creator verified.'
            )
        if (
            values.get('kyc_status') == Creator.KycStatus.REJECTED
            and not (values.get('kyc_review_reason') or '').strip()
        ):
            self.add_error(
                'kyc_review_reason', 'Give the creator a reason for the rejected identity review.'
            )
        if values.get('account_action') and not (values.get('action_reason') or '').strip():
            self.add_error('action_reason', 'Explain this account action for the audit history.')
        return values


@admin.register(Creator)
class CreatorAdmin(admin.ModelAdmin):
    """Admin configuration for the Creator model."""

    form = CreatorReviewForm

    def has_add_permission(self, request):
        return False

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
    list_editable = ()
    list_filter = (
        'kyc_status',
        'suspended_at',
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
    readonly_fields = (
        'user',
        'closed_at',
        'signup_pending',
        'kyc_id_type',
        'kyc_id_number',
        'kyc_id_document',
        'suspended_at',
        'suspension_reason',
        'payment_gateway_account_id',
        'created_at',
        'updated_at',
        'kyc_document_preview',
    )
    fieldsets = (
        (
            'Profile',
            {
                'fields': ('user', 'slug', 'bio'),
            },
        ),
        (
            'KYC Verification (Manual Review)',
            {
                'fields': (
                    'kyc_status',
                    'kyc_review_reason',
                    'review_identity_revision',
                    'kyc_id_type',
                    'kyc_id_number',
                    'kyc_id_document',
                    'kyc_document_preview',
                ),
                'description': 'Review the uploaded documents and change KYC status to "Verified" or "Rejected".',
            },
        ),
        (
            'Payment Gateway',
            {
                'fields': ('payment_gateway_account_id',),
                'description': 'Connected account ID from Razorpay/Stripe for split payments.',
            },
        ),
        (
            'Timestamps',
            {
                'fields': ('created_at', 'updated_at'),
                'classes': ('collapse',),
            },
        ),
        (
            'Account actions',
            {
                'fields': ('suspended_at', 'suspension_reason', 'account_action', 'action_reason'),
                'description': 'Suspension stops new purchases, renewals and payouts. Existing purchases and records are retained.',
            },
        ),
    )

    def save_model(self, request, obj, form, change):
        from django.utils import timezone

        from apps.common.security import creator_write_lock

        with creator_write_lock(obj.pk) if obj.pk else transaction.atomic():
            old = Creator.objects.get(pk=obj.pk) if obj.pk else None
            if (
                old
                and request.user.pk == obj.user_id
                and (
                    old.kyc_status != obj.kyc_status
                    or old.kyc_review_reason != obj.kyc_review_reason
                    or form.cleaned_data.get('account_action')
                )
            ):
                from django.core.exceptions import PermissionDenied

                raise PermissionDenied('Another operator must review your creator account.')
            if old and old.identity_revision != form.cleaned_data['review_identity_revision']:
                raise ValidationError('Identity details changed. Reload before reviewing.')
            action = form.cleaned_data.get('account_action')
            if action and obj.payouts.filter(status='processing').exists():
                raise ValidationError(
                    'Resolve the processing payout before changing this account state.'
                )
            if action == 'suspend':
                obj.suspended_at, obj.suspension_reason = (
                    timezone.now(),
                    form.cleaned_data['action_reason'].strip(),
                )
            elif action == 'resume':
                if old and old.closed_at:
                    raise ValidationError(
                        'A closed account cannot be restored through suspension controls.'
                    )
                obj.suspended_at, obj.suspension_reason = None, ''
            # Persist reviewed fields only; preserve concurrent account closure,
            # payout locking, profile settings and submitted document fields.
            if old:
                obj.save(
                    update_fields=[
                        'slug',
                        'bio',
                        'kyc_status',
                        'kyc_review_reason',
                        'suspended_at',
                        'suspension_reason',
                        'updated_at',
                    ]
                    if action
                    else ['slug', 'bio', 'kyc_status', 'kyc_review_reason', 'updated_at']
                )
            else:
                super().save_model(request, obj, form, change)
            if old and (
                old.kyc_status != obj.kyc_status or old.kyc_review_reason != obj.kyc_review_reason
            ):
                CreatorAction.objects.create(
                    creator=obj,
                    operator=request.user,
                    action='identity:' + obj.kyc_status,
                    reason=obj.kyc_review_reason,
                )
            if action:
                CreatorAction.objects.create(
                    creator=obj,
                    operator=request.user,
                    action=action,
                    reason=form.cleaned_data['action_reason'],
                )

    def changeform_view(self, request, object_id=None, form_url='', extra_context=None):
        try:
            return super().changeform_view(request, object_id, form_url, extra_context)
        except ValidationError as error:
            messages.error(request, '; '.join(error.messages))
            return redirect(request.path)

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
                return format_html(
                    '<a href="{0}" target="_blank"><img src="{0}" style="max-height: 200px; border-radius: 8px; border: 1px solid #ccc;" /></a>',
                    url,
                )
            return format_html(
                '<a href="{0}" target="_blank" class="button">View Uploaded Document</a>', url
            )
        return 'No document uploaded.'


# Preserve creator relationships and audit history through account closure.
admin.site.unregister(User)


@admin.register(User)
class PreservingUserAdmin(UserAdmin):
    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CreatorAction)
class CreatorActionAdmin(ReadOnlyLedgerAdmin):
    list_display = ('creator', 'operator', 'action', 'created_at')
    list_filter = ('action',)
