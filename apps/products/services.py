from django.core.exceptions import ValidationError
from apps.products.models import MembershipTier, DigitalProduct
from apps.common.utils import compress_image_to_webp, validate_product_file
from apps.common.security import creator_write_lock


def save_membership_tier(creator, title, description, benefits, price_in_paise, image=None, tier=None, is_active=True):
    with creator_write_lock(creator.pk):
        tier = tier or MembershipTier(creator=creator)
        tier.title, tier.description, tier.benefits, tier.price_in_paise = title, description, benefits, price_in_paise
        tier.is_active = is_active
        if image is False:
            tier.cover_image = None
        elif image and not getattr(image, '_committed', False):
            tier.cover_image = compress_image_to_webp(image)
        tier.full_clean(exclude=['active_slot'])
        tier.save()
        return tier


def create_membership_tier(creator, title, description, benefits, price_in_paise, image=None):
    return save_membership_tier(creator, title, description, benefits, price_in_paise, image)


def save_digital_product(creator, title, description, price_in_paise, digital_file=None, cover_image=None, preview_image=None, product=None, is_active=True):
    product = product or DigitalProduct(creator=creator)
    product.title, product.description, product.price_in_paise = title, description, price_in_paise
    product.is_active = is_active
    for field, image in [('cover_image', cover_image), ('preview_image', preview_image)]:
        if image is False:
            setattr(product, field, None)
        elif image and not getattr(image, '_committed', False):
            setattr(product, field, compress_image_to_webp(image))
    if digital_file and not getattr(digital_file, '_committed', False):
        validate_product_file(digital_file)
        product.digital_file = digital_file
    product.full_clean()
    product.save()
    return product


def create_digital_product(creator, title, description, price_in_paise, digital_file, cover_image=None, preview_image=None):
    return save_digital_product(creator, title, description, price_in_paise, digital_file, cover_image, preview_image)


def archive_listing(item):
    item.is_active = False
    item.save(update_fields=['is_active'])
