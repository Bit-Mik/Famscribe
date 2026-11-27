import wave
from io import BytesIO
from unittest.mock import patch
from zipfile import ZipFile

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from PIL import Image

from apps.common.test_support import ProjectTestCase
from apps.common.utils import PRODUCT_MAX_BYTES, validate_product_file
from apps.payments.services import create_checkout_transaction
from apps.products.forms import DigitalProductForm, MembershipTierForm
from apps.products.models import DigitalProduct
from apps.products.services import save_digital_product


class ProductUploadTests(ProjectTestCase):
    @override_settings(MIN_PAID_PRICE_PAISE=1000)
    def test_development_price_is_accepted_by_forms_storage_and_checkout(self):
        for form_class in (DigitalProductForm, MembershipTierForm):
            for price, valid in [('0', True), ('10', True), ('10.01', True), ('9.99', False)]:
                with self.subTest(form=form_class.__name__, price=price):
                    form = form_class(
                        {'title': 'Development price', 'price_in_inr': price, 'is_active': 'on'},
                        {
                            'digital_file': SimpleUploadedFile(
                                'guide.pdf', self.samples()['guide.pdf']
                            )
                        },
                        creator=self.creator,
                    )
                    self.assertEqual(form.is_valid(), valid, form.errors)
        self.client.force_login(self.user)
        for route, file in [
            ('products:product_list', SimpleUploadedFile('guide.pdf', self.samples()['guide.pdf'])),
            ('products:tier_list', None),
        ]:
            data = {'title': 'Development price', 'price_in_inr': '10'}
            if file:
                data['digital_file'] = file
            response = self.client.post(reverse(route), data)
            self.assertEqual(response.status_code, 302)
        product = self.creator.products.get(title='Development price')
        tier = self.creator.tiers.get(title='Development price')
        with patch(
            'apps.payments.gateway.RazorpayGateway.create_order',
            side_effect=lambda amount, receipt: {
                'id': f'order_{receipt}',
                'amount': amount,
                'currency': 'INR',
            },
        ) as create_order:
            for item in [dict(product=product), dict(tier=tier)]:
                result = create_checkout_transaction(self.creator, self.email, **item)
                self.assertEqual(result['transaction'].total_amount_paid, 1000)
                self.assertEqual(create_order.call_args.args[0], 1000)
        response = self.client.get(reverse('products:product_list'))
        self.assertContains(response, '₹10 or more')
        self.assertEqual(response.context['upload_policy']['min_paid_price_paise'], 1000)

    @override_settings(MIN_PAID_PRICE_PAISE=4900)
    def test_production_forms_and_checkout_keep_the_higher_minimum(self):
        form = DigitalProductForm(
            {'title': 'Production price', 'price_in_inr': '10'},
            {'digital_file': SimpleUploadedFile('guide.pdf', self.samples()['guide.pdf'])},
            creator=self.creator,
        )
        self.assertFalse(form.is_valid())
        self.assertIn('price_in_inr', form.errors)
        self.product.price_in_paise = 1000
        with self.assertRaisesMessage(ValidationError, 'at least ₹49'):
            create_checkout_transaction(self.creator, self.email, product=self.product)

    def samples(self):
        image = BytesIO()
        Image.new('RGB', (4, 4), 'green').save(image, 'PNG')
        archive = BytesIO()
        with ZipFile(archive, 'w') as bundle:
            bundle.writestr('readme.txt', 'Creator download.')
        audio = BytesIO()
        with wave.open(audio, 'wb') as sound:
            sound.setnchannels(1)
            sound.setsampwidth(2)
            sound.setframerate(8000)
            sound.writeframes(b'\0\0' * 16)
        return {
            'image.PNG': image.getvalue(),
            'guide.pdf': b'%PDF-1.7\ncreator guide',
            'bundle.zip': archive.getvalue(),
            'audio.wav': audio.getvalue(),
            'video.mp4': b'\x00\x00\x00\x18ftypisom\x00\x00\x00\x00isommp42',
            'logo.svg': b'<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0L10 10"/></svg>',
        }

    def test_product_formats_preserve_original_bytes_and_download_privately(self):
        self.client.force_login(self.user)
        for filename, data in self.samples().items():
            with self.subTest(filename=filename):
                product = save_digital_product(
                    self.creator, filename, '', 4900, SimpleUploadedFile(filename, data)
                )
                response = self.client.get(reverse('products:download_product', args=[product.pk]))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(b''.join(response.streaming_content), data)
                self.assertIn('attachment', response['Content-Disposition'])
                self.assertEqual(response['Cache-Control'], 'private, no-store')
                self.assertEqual(response['X-Content-Type-Options'], 'nosniff')

    def test_invalid_media_and_svg_entities_are_rejected_before_storage(self):
        for filename, data in {
            'empty.wav': b'',
            'audio.wav': b'not audio',
            'video.mp4': b'not video',
            'archive.zip': b'not a zip',
            'image.png': b'not an image',
            'logo.svg': b'<html/>',
            'broken.svg': b'<svg>',
            'entity.svg': b'<!DOCTYPE svg [<!ENTITY x "test">]><svg>&x;</svg>',
            'program.exe': b'MZ',
        }.items():
            with self.subTest(filename=filename), self.assertRaises(ValidationError):
                validate_product_file(SimpleUploadedFile(filename, data))
        oversized = SimpleUploadedFile('video.mp4', self.samples()['video.mp4'])
        oversized.size = PRODUCT_MAX_BYTES + 1
        with self.assertRaises(ValidationError):
            validate_product_file(oversized)

    def test_ajax_errors_are_field_specific_and_do_not_create_a_product(self):
        self.client.force_login(self.user)
        count = DigitalProduct.objects.count()
        response = self.client.post(
            reverse('products:product_list'),
            {
                'title': 'Invalid upload',
                'price_in_inr': '10',
                'digital_file': SimpleUploadedFile('bad.wav', b'bad'),
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('price_in_inr', response.json()['errors'])
        self.assertIn('digital_file', response.json()['errors'])
        self.assertEqual(DigitalProduct.objects.count(), count)
        response = self.client.post(
            reverse('products:product_list'),
            {
                'title': '   ',
                'price_in_inr': '49',
                'digital_file': SimpleUploadedFile('guide.pdf', self.samples()['guide.pdf']),
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('title', response.json()['errors'])
        self.assertEqual(DigitalProduct.objects.count(), count)

    def test_create_svg_and_edit_price_to_free_without_replacing_saved_file(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse('products:product_list'),
            {
                'title': 'SVG download',
                'price_in_inr': '49',
                'digital_file': SimpleUploadedFile('logo.svg', self.samples()['logo.svg']),
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['redirect_url'], reverse('products:product_list'))
        product = DigitalProduct.objects.get(title='SVG download')
        saved_name = product.digital_file.name
        response = self.client.post(
            reverse('products:product_edit', args=[product.pk]),
            {'title': product.title, 'price_in_inr': '0', 'description': ''},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(response.status_code, 200)
        product.refresh_from_db()
        self.assertEqual(product.price_in_paise, 0)
        self.assertEqual(product.digital_file.name, saved_name)

    def test_fallback_errors_keep_form_values_and_omit_raw_page_error_banner(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse('products:product_list'), {'title': 'Keep this title', 'price_in_inr': '10'}
        )
        self.assertContains(response, 'value="Keep this title"')
        self.assertContains(response, 'value="10"')
        self.assertContains(response, 'Paid items must cost at least ₹49.')
        self.assertNotContains(response, '<ul class="errorlist">')
