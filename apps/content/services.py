from pathlib import Path

from django.core.exceptions import ValidationError

from apps.common.utils import IMAGE_EXTENSIONS, compress_image_to_webp, validate_post_file
from apps.content.models import Post
from apps.payments.services import active_memberships


def save_post(creator, title, body, tier=None, media_file=None, post=None, public_teaser=None):
    if tier and tier.creator_id != creator.pk:
        raise ValidationError('The membership tier must belong to this creator.')
    post = post or Post(creator=creator)
    post.title, post.body, post.tier = title, body, tier
    if public_teaser is not None:
        post.public_teaser = public_teaser
    if media_file is False:
        post.media_file = None
    elif media_file and not getattr(media_file, '_committed', False):
        validate_post_file(media_file)
        if Path(media_file.name).suffix.lower() in IMAGE_EXTENSIONS:
            media_file = compress_image_to_webp(
                media_file, watermark=f'famscribe.com/creator/{creator.slug}'
            )
        post.media_file = media_file
    post.full_clean()
    post.save()
    return post


def can_buyer_view_post(email, post):
    if post.tier_id is None:
        return post.creator.user.is_active
    return bool(
        email and active_memberships(email, post.creator).filter(tier_id=post.tier_id).exists()
    )
