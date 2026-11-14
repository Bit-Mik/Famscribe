from django.contrib import admin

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
