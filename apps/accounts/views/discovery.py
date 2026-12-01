from urllib.parse import urlencode

from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, render
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_GET

from apps.accounts.models import Creator
from apps.common.security import buyer_email, owns_creator
from apps.common.utils import IMAGE_EXTENSIONS, VIDEO_TYPES
from apps.content.models import Post
from apps.payments.models import Transaction
from apps.payments.services import active_memberships
from apps.products.models import DigitalProduct


@xframe_options_sameorigin
@require_GET
def creator_profile_view(request, slug):
    creator = get_object_or_404(
        Creator.objects.select_related('user'),
        slug=slug,
        user__is_active=True,
        closed_at__isnull=True,
        suspended_at__isnull=True,
    )
    email = buyer_email(request)
    is_owner = owns_creator(request, creator.pk)
    tier_ids = (
        set(active_memberships(email, creator).values_list('tier_id', flat=True))
        if email
        else set()
    )
    posts_page = Paginator(
        creator.posts.published().select_related('tier').order_by('-created_at', '-pk'),
        20,
    ).get_page(request.GET.get('posts_page'))
    feed_data = []
    for post in posts_page:
        unlocked = is_owner or post.tier_id is None or post.tier_id in tier_ids
        if not unlocked:
            post.body = ''
            post.media_file = None
            post.video_poster = ''
        feed_data.append({'post': post, 'is_unlocked': unlocked})
    owned_ids = (
        set(
            Transaction.objects.filter(
                creator=creator,
                buyer_email=email,
                product__isnull=False,
                status=Transaction.Status.SUCCESSFUL,
                captured_at__isnull=False,
            ).values_list('product_id', flat=True)
        )
        if email
        else set()
    )
    products_page = Paginator(
        DigitalProduct.objects.filter(creator=creator, is_active=True).order_by(
            '-created_at', '-pk'
        ),
        12,
    ).get_page(request.GET.get('products_page'))
    products_data = []
    for product in products_page:
        unlocked = is_owner or product.price_in_paise == 0 or product.pk in owned_ids
        if not unlocked:
            product.preview_image = None
        products_data.append({'product': product, 'is_unlocked': unlocked})
    return render(
        request,
        'accounts/profile.html',
        {
            'creator': creator,
            'tiers': creator.tiers.filter(is_active=True),
            'feed_data': feed_data,
            'products_data': products_data,
            'visitor_email': email,
            'posts_page': posts_page,
            'products_page': products_page,
            'embed': request.GET.get('embed'),
        },
    )


@require_GET
def explore_view(request):
    query = request.GET.get('q', '').strip()[:200]
    filters = [
        ('all', 'All posts', 'grid'),
        ('photos', 'Photos', 'image'),
        ('videos', 'Videos', 'play'),
        ('notes', 'Notes', 'note'),
        ('creators', 'Creators', 'people'),
    ]
    selected = request.GET.get('type', 'all')
    if selected not in {key for key, _, _ in filters}:
        selected = 'all'
    public_posts = (
        Post.objects.published()
        .filter(
            tier__isnull=True,
            creator__user__is_active=True,
            creator__closed_at__isnull=True,
            creator__suspended_at__isnull=True,
        )
        .select_related('creator__user')
        .order_by('-created_at', '-pk')
    )
    creators = (
        Creator.objects.filter(
            user__is_active=True, closed_at__isnull=True, suspended_at__isnull=True
        )
        .filter(
            Q(tiers__is_active=True) | Q(posts__is_published=True) | Q(products__is_active=True)
        )
        .distinct()
        .select_related('user')
        .order_by('-created_at', '-pk')
    )
    if query:
        public_posts = public_posts.filter(
            Q(title__icontains=query)
            | Q(body__icontains=query)
            | Q(creator__user__username__icontains=query)
            | Q(creator__user__first_name__icontains=query)
            | Q(creator__user__last_name__icontains=query)
            | Q(creator__slug__icontains=query)
        )
        creators = creators.filter(
            Q(user__username__icontains=query)
            | Q(user__first_name__icontains=query)
            | Q(user__last_name__icontains=query)
            | Q(slug__icontains=query)
            | Q(bio__icontains=query)
        )
    photos = Q(pk__in=[])
    videos = Q(pk__in=[])
    for extension in IMAGE_EXTENSIONS:
        photos |= Q(media_file__iendswith=extension)
    for extension in VIDEO_TYPES:
        videos |= Q(media_file__iendswith=extension)
    if selected == 'photos':
        public_posts = public_posts.filter(photos)
    elif selected == 'videos':
        public_posts = public_posts.filter(videos)
    elif selected == 'notes':
        public_posts = public_posts.exclude(photos | videos)
    page = Paginator(creators if selected == 'creators' else public_posts, 24).get_page(
        request.GET.get('page')
    )
    from apps.common.discovery_cache import suggested_creators

    return render(
        request,
        'accounts/explore.html',
        {
            'page_obj': page,
            'public_posts': page if selected != 'creators' else [],
            'suggested_creators': suggested_creators(creators, query),
            'query': query,
            'selected_type': selected,
            'filters': [
                {
                    'key': key,
                    'label': label,
                    'icon': icon,
                    'url': '?' + urlencode({'q': query, 'type': key}),
                }
                for key, label, icon in filters
            ],
            'page_query': urlencode({'q': query, 'type': selected}),
        },
    )
