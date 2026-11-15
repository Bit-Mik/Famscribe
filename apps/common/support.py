"""Private, purchase-linked help requests. No external messages or provider writes."""

from urllib.parse import urlencode

from django import forms
from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from apps.accounts.models import BuyerIdentity
from apps.common.models import SupportMessage, SupportTicket
from apps.common.security import rate_limit
from apps.payments.models import Transaction
from apps.payments.services import PLATFORM_FEE_PERCENT, calculate_fees


class SupportForm(forms.Form):
    purchase = forms.UUIDField(
        required=False,
        label='Purchase reference (optional)',
        help_text='Find this in your purchase history. Leave it blank for a general question.',
    )
    subject = forms.CharField(max_length=150, label='What do you need help with?')
    message = forms.CharField(
        max_length=4000,
        label='Tell us what happened',
        widget=forms.Textarea(attrs={'rows': 5}),
        help_text='Include the problem and what you expected. Never include passwords, card numbers or identity documents.',
    )


@require_GET
def help_view(request):
    return render(request, 'common/help.html')


@require_GET
def pricing_view(request):
    fees = calculate_fees(10000)
    return render(
        request,
        'common/pricing.html',
        {
            'commission': PLATFORM_FEE_PERCENT,
            'example_fee': f'₹{fees["platform_fee"] / 100:.2f}',
            'example_earnings': f'₹{fees["creator_earnings"] / 100:.2f}',
        },
    )


@never_cache
def support_view(request):
    from apps.payments.wallet_views import member_email

    email = member_email(request)
    if not email:
        return redirect(
            reverse('accounts:buyer_signin') + '?' + urlencode({'next': request.get_full_path()})
        )
    buyer = get_object_or_404(BuyerIdentity, email=email, verified_at__isnull=False)
    form = SupportForm(request.POST or None, initial={'purchase': request.GET.get('purchase', '')})
    if request.method == 'POST' and form.is_valid():
        purchase = None
        reference = form.cleaned_data.get('purchase')
        if reference:
            purchase = Transaction.objects.filter(reference_id=reference, buyer_email=email).first()
            if purchase is None:
                form.add_error(
                    'purchase', 'We could not find this purchase for your signed-in email.'
                )
        if not form.errors:
            if not rate_limit('support', email, 10, 3600):
                form.add_error(None, 'Please wait before sending another request.')
            else:
                ticket = SupportTicket.objects.create(
                    buyer=buyer,
                    purchase=purchase,
                    subject=form.cleaned_data['subject'],
                    message=form.cleaned_data['message'],
                )
                messages.success(
                    request,
                    'Your request has been saved. Keep this reference and check this page for a reply.',
                )
                return redirect('support_ticket', reference=ticket.reference)
    return render(
        request, 'common/support.html', {'form': form, 'tickets': buyer.support_tickets.all()[:20]}
    )


@never_cache
def ticket_view(request, reference):
    from apps.payments.wallet_views import member_email

    email = member_email(request)
    if not email:
        return redirect(reverse('accounts:buyer_signin') + '?' + urlencode({'next': request.path}))
    ticket = get_object_or_404(
        SupportTicket.objects.select_related('purchase'),
        reference=reference,
        buyer__email=email,
        buyer__verified_at__isnull=False,
    )
    form = ReplyForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        if not rate_limit('support-reply', email, 30, 3600):
            form.add_error(None, 'Please wait before sending another message.')
        else:
            with transaction.atomic():
                ticket = SupportTicket.objects.select_for_update().get(pk=ticket.pk)
                if ticket.response and not ticket.conversation.filter(sender='staff').exists():
                    SupportMessage.objects.create(
                        ticket=ticket, sender='staff', body=ticket.response
                    )
                SupportMessage.objects.create(
                    ticket=ticket, sender='member', body=form.cleaned_data['message']
                )
                ticket.status = SupportTicket.Status.OPEN
                ticket.save(update_fields=['status', 'updated_at'])
            return redirect('support_ticket', reference=reference)
    return render(
        request,
        'common/support_ticket.html',
        {
            'ticket': ticket,
            'reply_form': form,
            'conversation': ticket.conversation.select_related('operator'),
        },
    )


class ReplyForm(forms.Form):
    message = forms.CharField(
        max_length=4000,
        label='Send a follow-up',
        widget=forms.Textarea(attrs={'rows': 4, 'class': 'dashboard-field'}),
    )
