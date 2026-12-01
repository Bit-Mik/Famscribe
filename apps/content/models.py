from pathlib import Path

from django.db import models
from django.utils import timezone

from apps.common.utils import IMAGE_EXTENSIONS, VIDEO_TYPES, validate_post_file


class PostQuerySet(models.QuerySet):
    def published(self):
        return self.filter(is_published=True)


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
    video_poster = models.ImageField(upload_to='post_posters/', blank=True)
    is_published = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = PostQuerySet.as_manager()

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


class PostVideoJob(models.Model):
    class Status(models.TextChoices):
        QUEUED = 'queued', 'Video queued'
        PROCESSING = 'processing', 'Processing video'
        FAILED = 'failed', 'Video processing failed'
        FINISHED = 'finished', 'Video ready'

    post = models.OneToOneField(
        Post, on_delete=models.SET_NULL, null=True, related_name='video_job'
    )
    source = models.FileField(upload_to='post_video_uploads/', blank=True)
    draft = models.JSONField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.QUEUED)
    attempts = models.PositiveSmallIntegerField(default=0)
    available_at = models.DateTimeField(default=timezone.now)
    error = models.TextField(blank=True)

    class Meta:
        indexes = [models.Index(fields=['status', 'available_at'], name='post_video_work_idx')]

    @property
    def in_progress(self):
        return self.status in (self.Status.QUEUED, self.Status.PROCESSING)
