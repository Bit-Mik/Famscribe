import mimetypes
from pathlib import Path

from django.core.files.storage import default_storage
from django.db.models import Q
from django.http import FileResponse, Http404
from django.views.decorators.http import require_GET

from apps.accounts.models import Creator
from apps.common.security import buyer_email, owns_creator
from apps.content.models import Post
from apps.content.services import can_buyer_view_post
from apps.payments.models import Transaction
from apps.products.models import DigitalProduct, MembershipTier


def can_download_product(request, product):
    if owns_creator(request, product.creator_id):
        return True
    if product.price_in_paise == 0 and product.is_active and product.creator.is_available:
        return True
    email = buyer_email(request)
    return bool(
        email
        and Transaction.objects.filter(
            product=product,
            buyer_email=email,
            status=Transaction.Status.SUCCESSFUL,
            captured_at__isnull=False,
        ).exists()
    )


@require_GET
def media_view(request, name):
    if not name or '..' in Path(name).parts or name.startswith('/') or '\\' in name:
        raise Http404
    public = False
    allowed = False
    force_download = False
    profile = (
        Creator.objects.select_related('user')
        .filter(Q(profile_picture=name) | Q(banner_image=name))
        .first()
    )
    tier_cover = (
        MembershipTier.objects.select_related('creator__user').filter(cover_image=name).first()
    )
    product_cover = (
        DigitalProduct.objects.select_related('creator__user').filter(cover_image=name).first()
    )
    if profile:
        public = profile.is_available
        allowed = public or owns_creator(request, profile.pk)
    elif tier_cover:
        public = tier_cover.is_active and tier_cover.creator.is_available
        allowed = public or owns_creator(request, tier_cover.creator_id)
    elif product_cover:
        public = product_cover.is_active and product_cover.creator.is_available
        allowed = public or owns_creator(request, product_cover.creator_id)
    else:
        product = (
            DigitalProduct.objects.select_related('creator__user')
            .filter(Q(digital_file=name) | Q(preview_image=name))
            .first()
        )
        if product:
            allowed = can_download_product(request, product)
            force_download = product.digital_file.name == name
        else:
            post = (
                Post.objects.select_related('tier', 'creator__user').filter(media_file=name).first()
            )
            if post:
                allowed = owns_creator(request, post.creator_id) or can_buyer_view_post(
                    buyer_email(request), post
                )
                public = post.tier_id is None and post.creator.is_available
            else:
                creator = Creator.objects.filter(kyc_id_document=name).first()
                if creator:
                    allowed = owns_creator(request, creator.pk) or (
                        request.user.is_authenticated
                        and request.user.is_staff
                        and request.user.has_perm('accounts.view_creator')
                    )
                    force_download = True
    if not allowed:
        raise Http404
    try:
        file = default_storage.open(name, 'rb')
    except (FileNotFoundError, OSError):
        raise Http404
    mime = mimetypes.guess_type(name)[0] or 'application/octet-stream'
    if not (mime.startswith('image/') or mime.startswith('video/')):
        force_download = True
    response = FileResponse(
        file, as_attachment=force_download, filename=Path(name).name, content_type=mime
    )
    response['Cache-Control'] = 'public, max-age=300' if public else 'private, no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    return response
