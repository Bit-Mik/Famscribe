from urllib.parse import urlencode

from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from apps.accounts.models import Creator
from apps.chat import services
from apps.chat.models import ChatMessage, ChatThread
from apps.common.security import buyer_email, creator_required, owns_creator, rate_limit
from apps.payments.gateway import GatewayUnavailable
from apps.payments.presentation import checkout_response


def message_window(thread, before=None):
    queryset = thread.messages.order_by('-pk')
    try:
        if before:
            queryset = queryset.filter(pk__lt=int(before))
    except (ValueError, TypeError):
        pass
    rows = list(queryset[:50])
    rows.reverse()
    return rows


def message_context(thread, viewer, before=None):
    rows = message_window(thread, before)
    return {
        'active_thread': thread,
        'messages_list': rows,
        'viewer': viewer,
        'earliest_message_id': rows[0].pk if rows else None,
        'has_older_messages': bool(rows and thread.messages.filter(pk__lt=rows[0].pk).exists()),
    }


@creator_required
@require_GET
def creator_inbox_view(request, thread_id=None):
    threads = request.creator.chat_threads.order_by('-updated_at')
    page = Paginator(threads, 25).get_page(request.GET.get('page'))
    active = (
        get_object_or_404(ChatThread, pk=thread_id, creator=request.creator)
        if thread_id
        else next(iter(page), None)
    )
    context = {
        'threads': page,
        'page_obj': page,
        'active_thread': active,
        'messages_list': [],
        'viewer': 'creator',
    }
    if active:
        services.mark_thread_read(active, 'creator')
        context.update(message_context(active, 'creator', request.GET.get('before')))
    return render(request, 'chat/dashboard_inbox.html', context)


@creator_required
@require_POST
def creator_send_message_view(request, thread_id):
    thread = get_object_or_404(ChatThread, pk=thread_id, creator=request.creator)
    if not rate_limit('creator-message', str(request.creator.pk), 60, 60):
        return JsonResponse({'error': 'Please wait before sending more messages.'}, status=429)
    try:
        services.post_chat_message(thread, ChatMessage.Sender.CREATOR, request.POST.get('body', ''))
    except ValidationError as error:
        return JsonResponse({'error': error.messages[0]}, status=400)
    if request.headers.get('HX-Request'):
        return render(
            request, 'chat/includes/message_list.html', message_context(thread, 'creator')
        )
    return redirect('chat:inbox_thread', thread_id=thread.pk)


@require_GET
def buyer_chat_view(request, creator_slug):
    creator = get_object_or_404(
        Creator.objects.select_related('user'),
        slug=creator_slug,
        user__is_active=True,
        closed_at__isnull=True,
        suspended_at__isnull=True,
        is_chat_enabled=True,
    )
    email = buyer_email(request)
    thread = services.get_or_create_thread(creator, email) if email else None
    cost = services.get_message_cost_paise(creator, email) if email else creator.chat_price_in_paise
    context = {
        'creator': creator,
        'visitor_email': email,
        'active_thread': thread,
        'messages_list': [],
        'cost_paise': cost,
        'cost_inr': cost / 100,
        'signin_url': reverse('accounts:buyer_signin') + '?' + urlencode({'next': request.path}),
    }
    if thread:
        services.mark_thread_read(thread, 'buyer')
        context.update(message_context(thread, 'buyer', request.GET.get('before')))
    return render(request, 'chat/buyer_chat.html', context)


@require_POST
def buyer_send_message_view(request, creator_slug):
    creator = get_object_or_404(
        Creator,
        slug=creator_slug,
        user__is_active=True,
        closed_at__isnull=True,
        suspended_at__isnull=True,
        is_chat_enabled=True,
    )
    email = buyer_email(request)
    if not email:
        return JsonResponse(
            {'error': 'Verify your email before sending messages.', 'signin_required': True},
            status=401,
        )
    if not rate_limit('buyer-message', email, 30, 60):
        return JsonResponse({'error': 'Please wait before sending more messages.'}, status=429)
    try:
        thread, checkout = services.send_buyer_message(creator, email, request.POST)
        if checkout is not None:
            return JsonResponse(checkout_response(checkout), status=202)
    except (ValidationError, ValueError) as error:
        return JsonResponse(
            {
                'error': error.messages[0]
                if isinstance(error, ValidationError)
                else 'Invalid payment request.'
            },
            status=400,
        )
    except GatewayUnavailable:
        return JsonResponse({'error': 'Payments are unavailable. No message was sent.'}, status=503)
    if request.headers.get('HX-Request'):
        return render(request, 'chat/includes/message_list.html', message_context(thread, 'buyer'))
    return redirect('chat:buyer_chat', creator_slug=creator.slug)


@never_cache
@require_GET
def thread_messages_fragment(request, thread_id):
    thread = get_object_or_404(ChatThread.objects.select_related('creator__user'), pk=thread_id)
    if owns_creator(request, thread.creator_id):
        viewer = 'creator'
    elif buyer_email(request) == thread.buyer_email:
        viewer = 'buyer'
    else:
        return HttpResponseForbidden('This conversation is private.')
    if 'after' in request.GET:
        after = request.GET['after']
        if (
            not after.isascii()
            or not after.isdecimal()
            or len(after) > 19
            or int(after) > 2**63 - 1
            or 'before' in request.GET
        ):
            return HttpResponseBadRequest('Invalid message cursor.')
        rows = list(thread.messages.filter(pk__gt=int(after)).order_by('pk')[:50])
        if not rows:
            return HttpResponse(status=204)
        unread = [row.pk for row in rows if row.sender_type != viewer and not row.is_read]
        if unread:
            thread.messages.filter(pk__in=unread, is_read=False).update(is_read=True)
        return render(
            request,
            'chat/includes/message_items.html',
            {
                'active_thread': thread,
                'messages_list': rows,
                'viewer': viewer,
            },
        )
    services.mark_thread_read(thread, viewer)
    return render(
        request,
        'chat/includes/message_list.html',
        message_context(thread, viewer, request.GET.get('before')),
    )
