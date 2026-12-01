from django import forms
from django.contrib import admin, messages

from apps.content.models import Post
from apps.content.services import is_video_upload, save_post


class PostAdminForm(forms.ModelForm):
    class Meta:
        model = Post
        fields = ('creator', 'tier', 'title', 'body', 'public_teaser', 'media_file')

    def clean(self):
        cleaned = super().clean()
        creator, tier = cleaned.get('creator'), cleaned.get('tier')
        if creator and tier and tier.creator_id != creator.pk:
            self.add_error('tier', 'The membership tier must belong to this creator.')
        job = getattr(self.instance, 'video_job', None) if self.instance.pk else None
        if job and job.in_progress:
            self.add_error(None, 'Wait for the current video to finish processing.')
        return cleaned


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    form = PostAdminForm
    list_display = ('title', 'creator', 'tier', 'is_published', 'has_media', 'created_at')
    list_filter = ('tier', 'created_at')
    search_fields = ('title', 'body', 'creator__slug', 'creator__user__username')
    readonly_fields = ('created_at', 'updated_at')

    def save_model(self, request, obj, form, change):
        upload = form.cleaned_data.get('media_file')
        saved = save_post(
            obj.creator,
            obj.title,
            obj.body,
            tier=obj.tier,
            media_file=upload,
            post=obj if change else None,
            public_teaser=obj.public_teaser,
            allow_creator_change=True,
        )
        obj.__dict__.update(saved.__dict__)
        if is_video_upload(upload):
            self.message_user(request, 'Video queued for processing.', level=messages.INFO)

    @admin.display(description='Has Media', boolean=True)
    def has_media(self, obj):
        return bool(obj.media_file)
