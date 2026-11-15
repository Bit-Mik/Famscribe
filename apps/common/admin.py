from django import forms
from django.contrib import admin
from django.db import transaction

from apps.common.models import SupportMessage, SupportTicket

admin.site.site_header = 'Famscribe operations'
admin.site.site_title = 'Famscribe admin'
admin.site.index_title = 'Creator reviews, payments and support'
admin.site.index_template = 'admin/operations_index.html'


class SupportReplyForm(forms.ModelForm):
    team_reply = forms.CharField(
        required=False, label='Send a new reply', max_length=4000, widget=forms.Textarea
    )

    class Meta:
        model = SupportTicket
        fields = ['status']


class SupportMessageInline(admin.TabularInline):
    model = SupportMessage
    fields = ('sender', 'body', 'created_at', 'operator')
    readonly_fields = fields
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(SupportTicket)
class SupportTicketAdmin(admin.ModelAdmin):
    form = SupportReplyForm
    inlines = [SupportMessageInline]
    list_display = ('reference', 'subject', 'status', 'created_at', 'updated_at')
    list_filter = ('status', 'created_at')
    search_fields = ('subject', 'reference', 'buyer__email', 'purchase__reference_id')
    readonly_fields = (
        'reference',
        'buyer',
        'purchase',
        'subject',
        'message',
        'response',
        'created_at',
        'updated_at',
    )
    fields = (*readonly_fields, 'status', 'team_reply')

    def save_model(self, request, obj, form, change):
        with transaction.atomic():
            old = SupportTicket.objects.select_for_update().get(pk=obj.pk)
            old.status = obj.status
            reply = form.cleaned_data.get('team_reply', '').strip()
            if reply:
                if old.response and not old.conversation.filter(sender='staff').exists():
                    SupportMessage.objects.create(ticket=old, sender='staff', body=old.response)
                SupportMessage.objects.create(
                    ticket=old, sender='staff', operator=request.user, body=reply
                )
                old.response = reply
            old.save(update_fields=['status', 'response', 'updated_at'])

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class ReadOnlyLedgerAdmin(admin.ModelAdmin):
    def get_readonly_fields(self, request, obj=None):
        return tuple(field.name for field in self.model._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class ArchiveAdmin(admin.ModelAdmin):
    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description='Archive selected listings')
    def archive(self, request, queryset):
        from apps.products.services import archive_listing

        for item in queryset:
            archive_listing(item)

    actions = ['archive']
