import logging
from pathlib import Path

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.common.utils import VIDEO_TYPES, validate_post_file
from apps.content.media import prepare_post_media
from apps.content.models import Post, PostVideoJob
from apps.payments.services import active_memberships

logger = logging.getLogger(__name__)


def is_video_upload(upload):
    return (
        bool(upload)
        and not getattr(upload, '_committed', False)
        and Path(upload.name).suffix.lower() in VIDEO_TYPES
    )


def delete_upload(storage, name):
    try:
        storage.delete(name)
    except Exception:
        logger.exception('Could not clean up a post video file.')
        return False
    return True


def save_post(
    creator,
    title,
    body,
    tier=None,
    media_file=None,
    post=None,
    public_teaser=None,
    *,
    allow_creator_change=False,
):
    if tier and tier.creator_id != creator.pk:
        raise ValidationError('The membership tier must belong to this creator.')

    job = None
    try:
        with transaction.atomic():
            existing = bool(post and post.pk)
            post = (
                Post.objects.select_for_update().get(pk=post.pk)
                if existing
                else Post(creator=creator)
            )
            if post.creator_id != creator.pk and not allow_creator_change:
                raise ValidationError('This post is unavailable.')
            previous_job = PostVideoJob.objects.filter(post=post).first() if existing else None
            if previous_job and previous_job.in_progress:
                raise ValidationError('Wait for the current video to finish processing.')
            if previous_job and not post.is_published and not media_file:
                raise ValidationError('Choose a replacement file to publish this draft.')
            if previous_job:
                PostVideoJob.objects.filter(pk=previous_job.pk).update(post=None)

            draft = {
                'creator_id': creator.pk,
                'title': title,
                'body': body,
                'tier_id': tier.pk if tier else None,
                'public_teaser': post.public_teaser if public_teaser is None else public_teaser,
            }
            if is_video_upload(media_file):
                validate_post_file(media_file)
                if not existing:
                    post = Post(**draft, is_published=False)
                    post.full_clean()
                    post.save()
                job = PostVideoJob(post=post, draft=draft)
                job.source.save(media_file.name, media_file, save=False)
                job.save()
                return post

            for field, value in draft.items():
                setattr(post, field, value)
            if media_file is False:
                post.media_file = None
                post.video_poster = ''
            elif media_file and not getattr(media_file, '_committed', False):
                post.media_file = prepare_post_media(media_file, creator)
                post.video_poster = ''
            post.is_published = True
            post.full_clean()
            post.save()
            return post
    except Exception:
        if job and job.source and job.source._committed:
            delete_upload(job.source.storage, job.source.name)
        raise


def can_buyer_view_post(email, post):
    if not post.is_published:
        return False
    if post.tier_id is None:
        return post.creator.is_available
    return bool(
        email and active_memberships(email, post.creator).filter(tier_id=post.tier_id).exists()
    )
