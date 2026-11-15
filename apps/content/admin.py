from django.contrib import admin

from apps.content.models import Post


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ('title', 'creator', 'tier', 'has_media', 'created_at')
    list_filter = ('tier', 'created_at')
    search_fields = ('title', 'body', 'creator__slug', 'creator__user__username')
    readonly_fields = ('created_at', 'updated_at')

    @admin.display(description='Has Media', boolean=True)
    def has_media(self, obj):
        return bool(obj.media_file)
