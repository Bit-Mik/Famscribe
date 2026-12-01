"""Shareable offers use the same access rules as protected media delivery."""

from urllib.parse import urlencode

from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from apps.common.security import buyer_email, owns_creator
from apps.content.models import Post
from apps.content.services import can_buyer_view_post
from apps.payments.models import MembershipPeriod, Transaction
from apps.payments.services import active_memberships
from apps.products.models import MembershipTier


def post_link(post):
    return reverse('accounts:post_detail', args=[post.creator.slug, post.pk])


@never_cache
@require_GET
def post_detail_view(request, slug, post_id):
    post = get_object_or_404(
        Post.objects.published().select_related('creator__user', 'tier'),
        pk=post_id,
        creator__slug=slug,
    )
    email = buyer_email(request)
    owner = owns_creator(request, post.creator_id)
    unlocked = owner or can_buyer_view_post(email, post)
    if not post.creator.is_available and not unlocked:
        raise Http404
    offer_url = None
    if post.tier_id:
        offer_url = (
            reverse('accounts:membership_detail', args=[slug, post.tier_id])
            + '?'
            + urlencode({'post': post.pk})
        )
    # Strip protected values from the presentation object, including metadata and media URLs.
    if not unlocked:
        post.body, post.media_file = '', None
        post.video_poster = ''
    return render(
        request,
        'accounts/post_detail.html',
        {
            'post': post,
            'creator': post.creator,
            'unlocked': unlocked,
            'owner': owner,
            'offer_url': offer_url,
            'can_join': post.creator.is_available and post.tier_id and post.tier.is_active,
            'canonical_url': request.build_absolute_uri(post_link(post)),
        },
    )


@never_cache
@require_GET
def membership_detail_view(request, slug, tier_id):
    tier = get_object_or_404(
        MembershipTier.objects.select_related('creator__user'), pk=tier_id, creator__slug=slug
    )
    email = buyer_email(request)
    owner = owns_creator(request, tier.creator_id)
    periods = MembershipPeriod.objects.filter(
        tier=tier,
        buyer_email=email or '',
        revoked_at__isnull=True,
        transaction__status=Transaction.Status.SUCCESSFUL,
        transaction__captured_at__isnull=False,
    ).order_by('starts_at')
    current = (
        active_memberships(email, tier.creator).filter(tier=tier).order_by('-expires_at').first()
        if email
        else None
    )
    upcoming = periods.filter(starts_at__gt=timezone.now()).first()
    if (not tier.creator.is_available or not tier.is_active) and not (owner or current or upcoming):
        raise Http404
    target = None
    if request.GET.get('post'):
        try:
            target = get_object_or_404(
                Post.objects.published(),
                pk=int(request.GET['post']),
                creator=tier.creator,
                tier=tier,
            )
        except (ValueError, TypeError):
            raise Http404
    membership_url = reverse('accounts:membership_detail', args=[slug, tier_id])
    access_url = post_link(target) if target else membership_url
    next_url = membership_url + ('?' + urlencode({'post': target.pk}) if target else '')
    posts = Paginator(
        tier.posts.published()
        .order_by('-created_at', '-pk')
        .values('pk', 'title', 'public_teaser'),
        24,
    ).get_page(request.GET.get('page'))
    return render(
        request,
        'accounts/membership_detail.html',
        {
            'tier': tier,
            'creator': tier.creator,
            'benefits': [line.strip() for line in tier.benefits.splitlines() if line.strip()],
            'posts': posts,
            'page_query': urlencode({'post': target.pk}) if target else '',
            'samples': tier.creator.posts.published()
            .filter(tier__isnull=True)
            .order_by('-created_at', '-pk')[:3]
            if tier.creator.is_available
            else [],
            'current': current,
            'upcoming': upcoming,
            'target_post': target,
            'access_url': access_url,
            'can_join': tier.is_active and tier.creator.is_available and not owner,
            'signin_url': reverse('accounts:buyer_signin') + '?' + urlencode({'next': next_url}),
            'canonical_url': request.build_absolute_uri(membership_url),
        },
    )
