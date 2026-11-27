from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.urls import reverse

from apps.common.test_support import ProjectTestCase
from apps.products.forms import MembershipTierForm
from apps.products.models import MembershipTier
from apps.products.services import archive_listing, save_digital_product


class ProductTests(ProjectTestCase):
    def test_rejected_membership_creation_preserves_draft_in_open_form(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse('products:tier_list'),
            {
                'title': 'My draft membership',
                'price_in_inr': '9',
                'description': 'Keep my description',
                'benefits': 'Keep my benefits',
            },
        )
        self.assertContains(response, 'value="My draft membership"')
        self.assertContains(response, 'value="9"')
        self.assertContains(response, '>Keep my description</textarea>')
        self.assertContains(response, '>Keep my benefits</textarea>')
        self.assertNotContains(
            response,
            'id="membership-modal-backdrop" data-modal-backdrop class="fixed inset-0 bg-zinc-900/40 dark:bg-black/60 backdrop-blur-sm z-50 hidden',
        )
        self.assertFalse(MembershipTier.objects.filter(title='My draft membership').exists())

    def test_decimal_and_free_prices_allowed_consistently(self):
        for price in ['0', '49', '49.99']:
            form = MembershipTierForm(
                {
                    'title': 'New',
                    'price_in_inr': price,
                    'description': '',
                    'benefits': '',
                    'is_active': 'on',
                },
                creator=self.creator,
            )
            self.assertTrue(form.is_valid(), form.errors)
        self.tier.price_in_paise = 4999
        self.tier.save()
        self.assertEqual(self.tier.price_display, '₹49.99')

    def test_duplicate_edit_returns_validation_instead_of_500(self):
        second = MembershipTier.objects.create(
            creator=self.creator, title='Silver', price_in_paise=4900
        )
        self.client.force_login(self.user)
        response = self.client.post(
            reverse('products:membership_edit', args=[second.pk]),
            {
                'title': 'Gold',
                'price_in_inr': '49',
                'description': '',
                'benefits': '',
                'is_active': 'on',
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(response.status_code, 400)
        second.refresh_from_db()
        self.assertEqual(second.title, 'Silver')

    def test_four_tier_limit_applies_to_model_and_database(self):
        for n in range(3):
            MembershipTier.objects.create(
                creator=self.creator, title=f'Tier {n}', price_in_paise=4900
            )
        with self.assertRaises(ValidationError):
            MembershipTier.objects.create(creator=self.creator, title='Fifth', price_in_paise=4900)
        with self.assertRaises(IntegrityError), transaction.atomic():
            MembershipTier.objects.bulk_create(
                [
                    MembershipTier(
                        creator=self.creator, title='Bulk fifth', price_in_paise=4900, active_slot=1
                    )
                ]
            )
        archive_listing(self.tier)
        MembershipTier.objects.create(
            creator=self.creator, title='Replacement', price_in_paise=4900
        )

    def test_database_blocks_underpriced_active_products(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            type(self.product).objects.filter(pk=self.product.pk).update(price_in_paise=100)

    def test_paid_media_is_protected_and_archived_purchase_remains_downloadable(self):
        self.assertEqual(self.client.get(self.product.digital_file.url).status_code, 404)
        self.txn(confirmed=True, product=self.product)
        self.signin()
        archive_listing(self.product)
        for url in [
            self.product.digital_file.url,
            reverse('products:download_product', args=[self.product.pk]),
        ]:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response['Cache-Control'], 'private, no-store')
            b''.join(response.streaming_content)

    def test_invalid_upload_is_rejected_and_real_pdf_is_saved(self):
        with self.assertRaises(ValidationError):
            save_digital_product(
                self.creator, 'Bad', '', 4900, SimpleUploadedFile('file.pdf', b'not a pdf')
            )
        product = save_digital_product(
            self.creator, 'PDF', '', 4900, SimpleUploadedFile('file.pdf', b'%PDF-1.7\ntest')
        )
        self.assertTrue(product.digital_file.storage.exists(product.digital_file.name))
