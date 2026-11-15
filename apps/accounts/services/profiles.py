from django.utils import timezone

from apps.accounts.models import Creator
from apps.common.security import creator_write_lock
from apps.common.utils import compress_image_to_webp, money_to_paise


def save_creator_settings(creator, data):
    with creator_write_lock(creator.pk):
        creator.chat_price_in_paise = money_to_paise(data.get('chat_price_in_inr') or 0)
        for field in ('profile_picture', 'banner_image'):
            image = data.get(field)
            if image and not getattr(image, '_committed', False):
                setattr(creator, field, compress_image_to_webp(image))
        creator.save(
            update_fields=[
                'slug',
                'bio',
                'profile_picture',
                'banner_image',
                'twitter_url',
                'instagram_url',
                'youtube_url',
                'website_url',
                'is_chat_enabled',
                'chat_price_in_paise',
                'updated_at',
            ]
        )
        parts = (data.get('name') or '').split(' ', 1)
        creator.user.first_name = parts[0]
        creator.user.last_name = parts[1] if len(parts) > 1 else ''
        creator.user.save(update_fields=['first_name', 'last_name'])
        return creator


def submit_kyc(creator, form):
    with creator_write_lock(creator.pk):
        creator = form.save(commit=False)
        creator.kyc_status = Creator.KycStatus.PENDING
        creator.kyc_review_reason = ''
        from django.db.models import F

        creator.identity_revision = F('identity_revision') + 1
        creator.save(
            update_fields=[
                'kyc_id_type',
                'kyc_id_number',
                'kyc_id_document',
                'kyc_status',
                'kyc_review_reason',
                'identity_revision',
                'updated_at',
            ]
        )
    return creator


def deactivate_creator(creator):
    with creator_write_lock(creator.pk):
        creator.closed_at = timezone.now()
        creator.signup_pending = False
        creator.save(update_fields=['closed_at', 'signup_pending', 'updated_at'])
        creator.user.is_active = False
        creator.user.save(update_fields=['is_active'])
        creator.products.update(is_active=False)
