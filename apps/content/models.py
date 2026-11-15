from pathlib import Path

from django.db import models

from apps.common.utils import IMAGE_EXTENSIONS, VIDEO_TYPES, validate_post_file


class Post(models.Model):
    creator = models.ForeignKey('accounts.Creator', on_delete=models.CASCADE, related_name='posts')
    tier = models.ForeignKey(
        'products.MembershipTier',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='posts',
        help_text='Leave blank for public posts',
    )
    title = models.CharField(max_length=255)
    body = models.TextField()
    public_teaser = models.TextField(
        blank=True,
        default='',
        max_length=1000,
        help_text='A short preview everyone can read. Keep the full member content in Content.',
    )
    media_file = models.FileField(
        upload_to='post_media/', validators=[validate_post_file], null=True, blank=True
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.title

    @property
    def media_type(self):
        return (
            VIDEO_TYPES.get(Path(self.media_file.name).suffix.lower(), '')
            if self.media_file
            else ''
        )

    @property
    def media_is_image(self):
        return bool(
            self.media_file and Path(self.media_file.name).suffix.lower() in IMAGE_EXTENSIONS
        )
