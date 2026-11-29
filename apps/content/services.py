from django.core.exceptions import ValidationError

from apps.content.media import prepare_post_media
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
        post.media_file = prepare_post_media(media_file, creator)
    post.full_clean()
    post.save()
    return post


def can_buyer_view_post(email, post):
    if post.tier_id is None:
        return post.creator.is_available
    return bool(
        email and active_memberships(email, post.creator).filter(tier_id=post.tier_id).exists()
    )
