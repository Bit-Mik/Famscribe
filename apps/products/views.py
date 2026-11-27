from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.http import FileResponse, Http404, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.common.security import creator_required
from apps.common.utils import money_to_paise, product_upload_policy
from apps.common.views import can_download_product
from apps.products import services
from apps.products.forms import DigitalProductForm, MembershipTierForm
from apps.products.models import DigitalProduct, MembershipTier


def save_form(creator, form, item=None):
    data = form.cleaned_data
    if isinstance(form, MembershipTierForm):
        return services.save_membership_tier(
            creator,
            data['title'],
            data['description'],
            data['benefits'],
            money_to_paise(data['price_in_inr']),
            image=data.get('cover_image'),
            tier=item,
            is_active=data.get('is_active', True),
        )
    return services.save_digital_product(
        creator,
        data['title'],
        data['description'],
        money_to_paise(data['price_in_inr']),
        digital_file=data.get('digital_file'),
        cover_image=data.get('cover_image'),
        preview_image=data.get('preview_image'),
        product=item,
        is_active=data.get('is_active', True),
    )


def listing_view(request, membership):
    form_class = MembershipTierForm if membership else DigitalProductForm
    data = request.POST.copy() if request.method == 'POST' else None
    if data is not None:
        data.setdefault('is_active', 'on')
    form = form_class(data, request.FILES or None, creator=request.creator)
    ajax = not membership and request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    if request.method == 'POST' and form.is_valid():
        try:
            with transaction.atomic():
                save_form(request.creator, form)
            messages.success(request, 'Listing created.')
            if ajax:
                return JsonResponse(
                    {'success': True, 'redirect_url': reverse('products:product_list')}
                )
            return redirect('products:tier_list' if membership else 'products:product_list')
        except ValidationError as error:
            form.add_error(None, error)
        except IntegrityError:
            form.add_error('title', 'A listing with this title already exists.')
    if request.method == 'POST' and ajax:
        return JsonResponse({'success': False, 'errors': form.errors}, status=400)
    items = (
        request.creator.tiers.order_by('-is_active', 'price_in_paise')
        if membership
        else request.creator.products.order_by('-created_at')
    )
    page = Paginator(items, 30).get_page(request.GET.get('page'))
    return render(
        request,
        'products/dashboard_tiers.html' if membership else 'products/dashboard_products.html',
        {
            'form': form,
            'tiers' if membership else 'products': page,
            'page_obj': page,
            'upload_policy': product_upload_policy() if not membership else {},
        },
    )


@creator_required
def tier_list_view(request):
    return listing_view(request, True)


@creator_required
def product_list_view(request):
    return listing_view(request, False)


def edit_view(request, item_id, membership):
    model = MembershipTier if membership else DigitalProduct
    item = get_object_or_404(model, pk=item_id, creator=request.creator)
    form_class = MembershipTierForm if membership else DigitalProductForm
    data = request.POST.copy() if request.method == 'POST' else None
    if data is not None and 'is_active' not in data:
        data['is_active'] = 'on' if item.is_active else ''
    form = form_class(data, request.FILES or None, instance=item, creator=request.creator)
    ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    if request.method == 'POST' and form.is_valid():
        try:
            with transaction.atomic():
                item = save_form(request.creator, form, item)
        except ValidationError as error:
            form.add_error(None, error)
        except IntegrityError:
            form.add_error('title', 'A listing with this title already exists.')
        else:
            if ajax:
                return JsonResponse(
                    {
                        'success': True,
                        'title': item.title,
                        'price_in_paise': item.price_in_paise,
                        'price_amount': item.price_amount,
                        'description': item.description,
                        'cover_image_url': item.cover_image.url if item.cover_image else None,
                        'redirect_url': reverse(
                            'products:tier_list' if membership else 'products:product_list'
                        ),
                    }
                )
            messages.success(request, 'Listing updated.')
            return redirect('products:tier_list' if membership else 'products:product_list')
    if request.method == 'POST' and ajax:
        return JsonResponse({'success': False, 'errors': form.errors}, status=400)
    return render(
        request,
        'products/dashboard_membership_edit.html'
        if membership
        else 'products/dashboard_product_edit.html',
        {
            'form': form,
            'tier' if membership else 'product': item,
            'upload_policy': product_upload_policy() if not membership else {},
        },
    )


@creator_required
def membership_edit_view(request, tier_id):
    return edit_view(request, tier_id, True)


@creator_required
def product_edit_view(request, product_id):
    return edit_view(request, product_id, False)


def archive_view(request, model, item_id, redirect_name):
    item = get_object_or_404(model, pk=item_id, creator=request.creator)
    services.archive_listing(item)
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'success': True})
    messages.success(request, 'Listing archived. Existing purchases are preserved.')
    return redirect(redirect_name)


@creator_required
@require_POST
def membership_delete_view(request, tier_id):
    return archive_view(request, MembershipTier, tier_id, 'products:tier_list')


@creator_required
@require_POST
def product_delete_view(request, product_id):
    return archive_view(request, DigitalProduct, product_id, 'products:product_list')


def download_product_view(request, product_id):
    from pathlib import Path

    product = get_object_or_404(
        DigitalProduct.objects.select_related('creator__user'), pk=product_id
    )
    if not can_download_product(request, product):
        return HttpResponseForbidden('Sign in with the verified email used for this purchase.')
    if not product.digital_file:
        raise Http404
    try:
        response = FileResponse(
            product.digital_file.open('rb'),
            as_attachment=True,
            filename=Path(product.digital_file.name).name,
        )
    except (OSError, FileNotFoundError):
        raise Http404
    response['Cache-Control'] = 'private, no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    return response
