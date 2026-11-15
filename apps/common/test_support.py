from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import BankAccount, BuyerIdentity, Creator
from apps.payments.models import Transaction
from apps.payments.services import calculate_fees
from apps.products.models import DigitalProduct, MembershipTier


class ProjectFixtures:
    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user(
            username='creator', email='creator@example.com', password='StrongDemo!234'
        )
        self.creator = Creator.objects.create(
            user=self.user, slug='artist', kyc_status='verified', chat_price_in_paise=9900
        )
        self.tier = MembershipTier.objects.create(
            creator=self.creator, title='Gold', price_in_paise=9900
        )
        self.product = DigitalProduct.objects.create(
            creator=self.creator,
            title='Guide',
            price_in_paise=9900,
            digital_file=SimpleUploadedFile('guide.pdf', b'%PDF-1.7\nverified test fixture'),
        )
        self.email = 'fan@example.com'
        self.transfers = patch(
            'apps.payments.gateway.RazorpayGateway.payment_transfers', return_value=[]
        )
        self.transfers.start()
        self.addCleanup(self.transfers.stop)

    def signin(self, email=None, client=None):
        client = client or self.client
        identity, _ = BuyerIdentity.objects.get_or_create(
            email=email or self.email, defaults={'verified_at': timezone.now()}
        )
        session = client.session
        session['buyer_identity_id'] = str(identity.pk)
        session.save()
        from django.conf import settings

        client.cookies[settings.SESSION_COOKIE_NAME] = session.session_key
        return client

    def txn(self, amount=9900, confirmed=False, **kwargs):
        fees = calculate_fees(amount) if amount else {'platform_fee': 0, 'creator_earnings': 0}
        values = dict(
            creator=self.creator,
            buyer_email=self.email,
            total_amount_paid=amount,
            platform_fee_taken=fees['platform_fee'],
            creator_earnings=fees['creator_earnings'],
            status='successful' if confirmed else 'pending',
            captured_at=timezone.now() if confirmed else None,
            funds_reconciled=confirmed,
        )
        values.update(kwargs)
        return Transaction.objects.create(**values)

    def payment(self, txn, **kwargs):
        values = dict(
            id='pay_' + str(txn.pk),
            order_id=txn.gateway_transaction_id,
            amount=txn.total_amount_paid,
            currency='INR',
            status='captured',
            amount_refunded=0,
            created_at=int(timezone.now().timestamp()),
        )
        values.update(kwargs)
        return values

    def bank(self, verified=True, reviewed=True):
        bank = BankAccount.objects.create(
            creator=self.creator,
            account_holder_name='Creator',
            account_number='12345678901',
            ifsc_code='HDFC0000001',
            is_verified=verified,
            fund_account_id='fa_fixture' if verified else '',
        )
        if reviewed:
            reviewer, _ = User.objects.get_or_create(
                username='bank-reviewer', defaults={'is_staff': True, 'is_superuser': True}
            )
            from apps.accounts.services import review_bank_account

            bank = review_bank_account(
                bank.pk, reviewer, 'approved', expected_revision=bank.revision
            )
        return bank


class ProjectTestCase(ProjectFixtures, TestCase):
    pass
