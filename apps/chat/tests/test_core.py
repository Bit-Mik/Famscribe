from unittest.mock import patch

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.chat.models import ChatMessage, ChatThread
from apps.chat.services import get_or_create_thread, post_chat_message
from apps.common.test_support import ProjectTestCase
from apps.payments.models import Transaction
from apps.payments.services import process_successful_payment


class ChatTests(ProjectTestCase):
    def test_thread_is_private_and_unauthorized_poll_does_not_mark_read(self):
        thread = get_or_create_thread(self.creator, self.email)
        message = post_chat_message(thread, 'creator', 'Private answer')
        url = reverse('chat:thread_fragment', args=[thread.pk])
        self.assertEqual(self.client.get(url).status_code, 403)
        self.signin('other@example.com')
        self.assertEqual(self.client.get(url).status_code, 403)
        message.refresh_from_db()
        self.assertFalse(message.is_read)
        self.signin()
        self.assertContains(self.client.get(url), 'Private answer')
        message.refresh_from_db()
        self.assertTrue(message.is_read)

    def test_disabled_chat_rejects_direct_requests(self):
        self.creator.is_chat_enabled = False
        self.creator.save()
        self.signin()
        self.assertEqual(
            self.client.post(
                reverse('chat:buyer_send', args=[self.creator.slug]), {'body': 'message'}
            ).status_code,
            404,
        )
        self.assertEqual(ChatMessage.objects.count(), 0)

    def test_paid_message_requires_checkout_then_capture_and_delivers_once(self):
        self.signin()
        with patch(
            'apps.payments.gateway.RazorpayGateway.create_order',
            return_value={'id': 'order_message', 'amount': 9900, 'currency': 'INR'},
        ):
            response = self.client.post(
                reverse('chat:buyer_send', args=[self.creator.slug]), {'body': 'Paid question'}
            )
        self.assertEqual(response.status_code, 202)
        self.assertEqual(ChatMessage.objects.count(), 0)
        txn = Transaction.objects.get()
        self.assertEqual(txn.status, 'pending')
        for _ in range(2):
            process_successful_payment(txn.gateway_transaction_id, self.payment(txn))
        self.assertEqual(ChatMessage.objects.count(), 1)
        self.assertEqual(ChatMessage.objects.get().transaction_id, txn.pk)

    def test_supplied_transaction_cannot_fund_arbitrary_message(self):
        self.signin()
        txn = self.txn(confirmed=True, product=self.product)
        self.assertEqual(
            self.client.post(
                reverse('chat:buyer_send', args=[self.creator.slug]),
                {'body': 'bad', 'transaction_id': txn.pk},
            ).status_code,
            400,
        )
        self.assertEqual(ChatMessage.objects.count(), 0)

    def test_free_chat_and_creator_reply(self):
        self.creator.chat_price_in_paise = 0
        self.creator.save()
        self.signin()
        url = reverse('chat:buyer_send', args=[self.creator.slug])
        self.assertEqual(
            self.client.post(url, {'body': 'Hello'}, HTTP_HX_REQUEST='true').status_code, 200
        )
        thread = ChatThread.objects.get()
        self.client.force_login(self.user)
        self.assertContains(
            self.client.post(
                reverse('chat:creator_send', args=[thread.pk]),
                {'body': 'Reply'},
                HTTP_HX_REQUEST='true',
            ),
            'Reply',
        )

    def test_polling_is_bounded_with_older_history_link(self):
        thread = get_or_create_thread(self.creator, self.email)
        ChatMessage.objects.bulk_create(
            [
                ChatMessage(thread=thread, sender_type='creator', body=f'Question {n}')
                for n in range(80)
            ]
        )
        self.signin()
        response = self.client.get(reverse('chat:thread_fragment', args=[thread.pk]))
        self.assertEqual(len(response.context['messages_list']), 50)
        self.assertContains(response, 'Load older messages')
        older = self.client.get(
            reverse('chat:thread_fragment', args=[thread.pk]),
            {'before': response.context['earliest_message_id']},
        )
        self.assertEqual(len(older.context['messages_list']), 30)

    def test_guest_screen_only_offers_verified_signin(self):
        response = self.client.get(reverse('chat:buyer_chat', args=[self.creator.slug]))
        self.assertContains(response, 'Verify email and start chatting')
        self.assertNotContains(response, 'name="buyer_email"')

    def test_incremental_poll_returns_only_new_rows_and_idle_poll_does_not_write(self):
        thread = get_or_create_thread(self.creator, self.email)
        earlier = post_chat_message(thread, 'creator', 'Previous reply')
        newer = post_chat_message(thread, 'creator', 'Newest reply')
        url = reverse('chat:thread_fragment', args=[thread.pk])
        self.assertEqual(self.client.get(url, {'after': earlier.pk}).status_code, 403)
        self.signin()
        result = self.client.get(url, {'after': earlier.pk})
        self.assertNotContains(result, earlier.body)
        self.assertContains(result, newer.body)
        newer.refresh_from_db()
        earlier.refresh_from_db()
        self.assertTrue(newer.is_read)
        self.assertFalse(earlier.is_read)
        with CaptureQueriesContext(connection) as queries:
            idle = self.client.get(url, {'after': newer.pk})
        self.assertEqual(idle.status_code, 204)
        self.assertFalse(idle.content)
        self.assertFalse(any(row['sql'].lstrip().startswith('UPDATE') for row in queries))
        self.assertEqual(self.client.get(url, {'after': 2**63}).status_code, 400)
