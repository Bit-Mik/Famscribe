from django import forms
from django.contrib import admin

from apps.content.media import prepare_post_media
from apps.content.models import Post


class PostAdminForm(forms.ModelForm):
    class Meta:
        model = Post
        fields = '__all__'

    def clean_media_file(self):
        media = self.cleaned_data.get('media_file')
        creator = self.cleaned_data.get('creator')
        if creator and media and not getattr(media, '_committed', False):
            return prepare_post_media(media, creator)
        return media


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    form = PostAdminForm
    list_display = ('title', 'creator', 'tier', 'has_media', 'created_at')
    list_filter = ('tier', 'created_at')
    search_fields = ('title', 'body', 'creator__slug', 'creator__user__username')
    readonly_fields = ('created_at', 'updated_at')

    @admin.display(description='Has Media', boolean=True)
    def has_media(self, obj):
        return bool(obj.media_file)
