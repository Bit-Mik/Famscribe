from urllib.parse import urlencode

from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from apps.accounts.models import Creator
from apps.chat import services
from apps.chat.models import ChatMessage, ChatThread
from apps.common.security import buyer_email, creator_required, owns_creator, rate_limit
from apps.payments.gateway import GatewayUnavailable
from apps.payments.presentation import checkout_response
from apps.payments.services import create_checkout_transaction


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
    threads = request.creator.chat_threads.annotate(
        unread_creator=Count(
            'messages', filter=Q(messages__sender_type='buyer', messages__is_read=False)
        )
    ).order_by('-updated_at')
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
        if request.POST.get('transaction_id'):
            raise ValidationError('Message delivery is completed by the verified payment service.')
        body = request.POST.get('body', '').strip()
        if not body or len(body) > 2000:
            raise ValidationError('Messages must contain 1–2000 characters.')
        if services.get_message_cost_paise(creator, email) > 0:
            if request.POST.get('payment_method') == 'wallet':
                from apps.payments.wallet import purchase

                result = purchase(
                    email,
                    creator,
                    request.POST.get('request_key'),
                    message_body=body,
                    expected_amount=int(request.POST.get('expected_amount', '-1')),
                )
            else:
                result = create_checkout_transaction(creator, email, message_body=body)
            return JsonResponse(checkout_response(result), status=202)
        thread = services.get_or_create_thread(creator, email, request.POST.get('buyer_name', ''))
        services.post_chat_message(thread, ChatMessage.Sender.BUYER, body)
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


@require_GET
def thread_messages_fragment(request, thread_id):
    thread = get_object_or_404(ChatThread.objects.select_related('creator'), pk=thread_id)
    if owns_creator(request, thread.creator_id):
        viewer = 'creator'
    elif buyer_email(request) == thread.buyer_email:
        viewer = 'buyer'
    else:
        return HttpResponseForbidden('This conversation is private.')
    services.mark_thread_read(thread, viewer)
    return render(
        request,
        'chat/includes/message_list.html',
        message_context(thread, viewer, request.GET.get('before')),
    )
