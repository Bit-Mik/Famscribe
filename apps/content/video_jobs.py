"""Process durable video jobs outside the request process."""

import logging
from contextlib import ExitStack
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.content.media import process_video
from apps.content.models import Post, PostVideoJob
from apps.content.services import delete_upload
from apps.products.models import MembershipTier

logger = logging.getLogger(__name__)
Status = PostVideoJob.Status
MAX_ATTEMPTS = 3
LEASE = timedelta(minutes=10)


def current_attempt(job):
    return PostVideoJob.objects.filter(pk=job.pk, status=Status.PROCESSING, attempts=job.attempts)


def clean_source(job):
    queryset = PostVideoJob.objects.filter(pk=job.pk, source=job.source.name)
    if job.source and not delete_upload(job.source.storage, job.source.name):
        queryset.update(available_at=timezone.now() + timedelta(minutes=1))
        return
    if job.post_id is None or job.status == Status.FINISHED:
        queryset.delete()
    else:
        queryset.update(source='')


def finish(job, video_name, poster_name):
    with transaction.atomic():
        post = Post.objects.select_for_update().filter(pk=job.post_id).first()
        current = current_attempt(job).select_for_update().first()
        if current is None:
            return False
        if not post or current.post_id != post.pk:
            current_attempt(job).update(status=Status.FINISHED, available_at=timezone.now())
            return False

        if (
            current.draft['tier_id']
            and not MembershipTier.objects.filter(
                pk=current.draft['tier_id'], creator_id=current.draft['creator_id']
            ).exists()
        ):
            raise ValidationError(
                'The membership tier is unavailable. Choose a tier and upload again.'
            )
        for field, value in current.draft.items():
            setattr(post, field, value)
        post.media_file = video_name
        post.video_poster = poster_name
        post.is_published = True
        post.full_clean(exclude=['media_file', 'video_poster'])
        post.save()
        current_attempt(job).update(
            status=Status.FINISHED,
            available_at=timezone.now(),
            source='' if video_name == job.source.name else job.source.name,
        )
        return True


def process_claimed(job):
    saved_files = []
    published = False
    error = 'Video processing is temporarily unavailable.'
    retry = False
    try:
        with ExitStack() as resources:
            source = resources.enter_context(job.source.open('rb')).file
            video, poster = process_video(source, job.source.name)
            video_name = job.source.name
            poster_name = ''
            for name, content in (('media_file', video), ('video_poster', poster)):
                if content is None or content is source:
                    continue
                resources.enter_context(content)
                field = Post._meta.get_field(name)
                filename = f'{job.pk}-{job.attempts}-{content.name}'
                saved = field.storage.save(
                    field.generate_filename(job.post, filename),
                    content,
                    max_length=field.max_length,
                )
                saved_files.append((field.storage, saved))
                if name == 'media_file':
                    video_name = saved
                else:
                    poster_name = saved
        published = finish(job, video_name, poster_name)
        return
    except ValidationError as failure:
        error = failure.messages[0]
    except Exception:
        logger.exception('Post video job %s failed on attempt %s.', job.pk, job.attempts)
        retry = job.attempts < MAX_ATTEMPTS
    finally:
        if not published:
            for storage, name in saved_files:
                delete_upload(storage, name)

    current_attempt(job).update(
        status=Status.QUEUED if retry else Status.FAILED,
        available_at=timezone.now()
        + (timedelta(seconds=30 * job.attempts) if retry else timedelta()),
        error='' if retry else error + ' Upload the video again to retry.',
    )


def process_next_video():
    now = timezone.now()
    work = PostVideoJob.objects.filter(available_at__lte=now).filter(
        Q(status__in=[Status.QUEUED, Status.PROCESSING, Status.FINISHED])
        | Q(post__isnull=True)
        | ~Q(source='')
    )
    job = work.order_by('available_at', 'pk').first()
    if job is None:
        return False
    if job.post_id is None or not job.in_progress:
        clean_source(job)
        return True

    claimed = work.filter(pk=job.pk, status=job.status, attempts=job.attempts)
    if job.attempts >= MAX_ATTEMPTS:
        claimed.update(
            status=Status.FAILED,
            error='Video processing was interrupted. Upload the video again to retry.',
        )
    elif claimed.update(
        status=Status.PROCESSING, attempts=job.attempts + 1, available_at=now + LEASE
    ):
        job.attempts += 1
        process_claimed(job)
    return True
