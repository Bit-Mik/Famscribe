from django.test import Client
from django.urls import reverse

from apps.common.models import SupportMessage, SupportTicket
from apps.common.test_support import ProjectTestCase


class SupportRequestTests(ProjectTestCase):
    def test_followups_preserve_history_reopen_ticket_and_remain_private(self):
        from types import SimpleNamespace

        from django.contrib import admin
        from django.contrib.auth.models import User
        from django.test import RequestFactory

        from apps.common.admin import SupportTicketAdmin

        self.signin()
        ticket = SupportTicket.objects.create(
            buyer=self.creator_buyer(),
            subject='Wallet question',
            message='First question',
            response='Earlier team answer',
            status='resolved',
        )
        url = reverse('support_ticket', args=[ticket.reference])
        self.client.post(url, {'message': 'I still need help'})
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, 'open')
        self.assertContains(self.client.get(url), 'Earlier team answer')
        operator = User.objects.create_user('support-team', is_staff=True)
        request = RequestFactory().post('/admin/')
        request.user = operator
        panel = SupportTicketAdmin(SupportTicket, admin.site)
        ticket.status = 'resolved'
        panel.save_model(
            request, ticket, SimpleNamespace(cleaned_data={'team_reply': 'New team answer'}), True
        )
        page = self.client.get(url)
        for body in [
            'First question',
            'Earlier team answer',
            'I still need help',
            'New team answer',
        ]:
            self.assertContains(page, body)
        self.assertEqual(
            SupportMessage.objects.filter(sender='staff', operator=operator).count(), 1
        )
        stranger = Client()
        self.signin('other@example.test', stranger)
        self.assertEqual(stranger.post(url, {'message': 'Forged reply'}).status_code, 404)
        self.assertEqual(SupportMessage.objects.count(), 3)
        csrf = Client(enforce_csrf_checks=True)
        self.signin(client=csrf)
        self.assertEqual(csrf.post(url, {'message': 'No CSRF'}).status_code, 403)

    def creator_buyer(self):
        from apps.accounts.models import BuyerIdentity

        return BuyerIdentity.objects.get(email=self.email)

    def test_only_verified_owner_can_link_purchase_and_read_ticket(self):
        purchase = self.txn(confirmed=True, product=self.product)
        self.assertEqual(self.client.get(reverse('support')).status_code, 302)
        self.signin()
        response = self.client.post(
            reverse('support'),
            {
                'subject': 'Cannot open file',
                'message': 'Please help with access.',
                'purchase': purchase.reference_id,
            },
        )
        self.assertEqual(response.status_code, 302)
        ticket = SupportTicket.objects.get()
        self.assertEqual(ticket.purchase, purchase)
        self.assertContains(self.client.get(response.url), 'Please help with access.')
        ticket.response = 'Try your purchase download link.'
        ticket.status = 'resolved'
        ticket.save()
        self.assertContains(self.client.get(response.url), ticket.response)
        outsider = Client()
        self.signin('someone@example.test', outsider)
        self.assertEqual(outsider.get(response.url).status_code, 404)
        result = outsider.post(
            reverse('support'),
            {'subject': 'Other', 'message': 'A question', 'purchase': purchase.reference_id},
        )
        self.assertContains(result, 'We could not find this purchase for your signed-in email.')
        self.assertEqual(SupportTicket.objects.count(), 1)

    def test_form_is_csrf_protected_bounded_rate_limited_and_escapes_text(self):
        self.signin()
        csrf_client = Client(enforce_csrf_checks=True)
        self.signin(client=csrf_client)
        self.assertEqual(
            csrf_client.post(
                reverse('support'), {'subject': 'Question', 'message': 'Details'}
            ).status_code,
            403,
        )
        self.client.post(
            reverse('support'),
            {'subject': '<script>evil()</script>', 'message': '<script>secret()</script>'},
        )
        ticket = SupportTicket.objects.get()
        self.assertNotContains(
            self.client.get(reverse('support_ticket', args=[ticket.reference])),
            '<script>secret()</script>',
        )
        self.client.post(reverse('support'), {'subject': 'Question', 'message': 'x' * 4001})
        self.assertEqual(SupportTicket.objects.count(), 1)
        from unittest.mock import patch

        with patch('apps.common.support.rate_limit', return_value=False):
            response = self.client.post(
                reverse('support'), {'subject': 'Question', 'message': 'Details'}
            )
        self.assertContains(response, 'Please wait before sending another request.')
        self.assertEqual(SupportTicket.objects.count(), 1)

    def test_fee_page_uses_actual_commission_and_help_describes_current_terms(self):
        response = self.client.get(reverse('pricing'))
        self.assertContains(response, '15%')
        self.assertContains(response, '₹15.00')
        self.assertContains(response, '₹85.00')
        self.assertContains(self.client.get(reverse('help')), 'will not be charged automatically')
