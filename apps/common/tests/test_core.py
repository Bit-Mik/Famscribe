from decimal import Decimal
from io import BytesIO
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.template.loader import get_template
from django.test import Client
from django.urls import reverse
from PIL import Image

from apps.accounts.forms import BankAccountForm
from apps.accounts.services import save_creator_settings
from apps.common.test_support import ProjectTestCase
from apps.common.utils import (
    compress_image_to_webp,
    money_to_paise,
    validate_image_file,
    validate_kyc_file,
)
from apps.content.models import Post
from apps.content.services import save_post
from apps.payments.models import Transaction
from apps.products.services import save_digital_product


class CommonTests(ProjectTestCase):
    def image(self):
        buffer = BytesIO()
        Image.new('RGB', (100, 60), 'blue').save(buffer, 'PNG')
        return SimpleUploadedFile('image.png', buffer.getvalue(), content_type='image/png')

    def test_money_conversion_is_exact_and_rejects_invalid_values(self):
        self.assertEqual(money_to_paise('49.99'), 4999)
        for amount in ['NaN', 'Infinity', '-1', '1.001', 'bad']:
            with self.assertRaises(ValidationError):
                money_to_paise(amount)

    def test_native_image_conversion_reduces_large_png_as_webp(self):
        buffer = BytesIO()
        Image.new('RGB', (2560, 1440), 'blue').save(buffer, 'PNG')
        original = SimpleUploadedFile('large.png', buffer.getvalue())
        compressed = compress_image_to_webp(original, watermark='famscribe')
        self.assertLess(compressed.size, original.size)
        with Image.open(compressed) as image:
            self.assertEqual(image.format, 'WEBP')
            self.assertLessEqual(max(image.size), 1600)

    def test_image_validation_rejects_corruption_and_size(self):
        with self.assertRaises(ValidationError):
            validate_image_file(SimpleUploadedFile('bad.png', b'corrupt'))
        image = self.image()
        image.size = 11 * 1024 * 1024
        with self.assertRaises(ValidationError):
            validate_image_file(image)
        with self.assertRaises(ValidationError):
            validate_kyc_file(SimpleUploadedFile('evil.html', b'<script>'))

    def test_all_service_image_paths_compress(self):
        post = save_post(self.creator, 'Image', 'Body', media_file=self.image())
        product = save_digital_product(
            self.creator,
            'Cover',
            '',
            4900,
            SimpleUploadedFile('x.txt', b'plain'),
            cover_image=self.image(),
            preview_image=self.image(),
        )
        self.assertTrue(post.media_file.name.endswith('.webp'))
        self.assertTrue(product.cover_image.name.endswith('.webp'))
        self.assertTrue(product.preview_image.name.endswith('.webp'))
        save_creator_settings(
            self.creator,
            {
                'profile_picture': self.image(),
                'name': 'Display Name',
                'chat_price_in_inr': Decimal('49.99'),
            },
        )
        self.assertTrue(self.creator.profile_picture.name.endswith('.webp'))
        self.assertEqual(self.creator.chat_price_in_paise, 4999)

    def test_bank_form_validates_ifsc_and_account_number(self):
        form = BankAccountForm(
            {'account_holder_name': 'Creator', 'account_number': 'bad', 'ifsc_code': 'bad'}
        )
        self.assertFalse(form.is_valid())
        self.assertIn('account_number', form.errors)
        self.assertIn('ifsc_code', form.errors)
        for number in ('12345678x', '123456.78', '１２３４５６７８９', '²' * 9):
            form = BankAccountForm(
                {
                    'account_holder_name': 'Creator',
                    'account_number': number,
                    'ifsc_code': 'HDFC0000001',
                }
            )
            self.assertFalse(form.is_valid())
            self.assertIn('account_number', form.errors)
        form = BankAccountForm(
            {
                'account_holder_name': 'Creator',
                'account_number': '000123456789',
                'ifsc_code': 'HDFC0000001',
            }
        )
        self.assertTrue(form.is_valid())
        self.assertEqual(form.cleaned_data['account_number'], '000123456789')

    def test_kyc_document_and_legacy_files_remain_private(self):
        name = 'creators/kyc_docs/legacy.pdf'
        path = Path(settings.LEGACY_MEDIA_ROOT) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'%PDF-1.7\nprivate')
        self.creator.kyc_id_document = name
        self.creator.save()
        url = self.creator.kyc_id_document.url
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.user)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertIn('attachment', response['Content-Disposition'])
        self.assertEqual(b''.join(response.streaming_content), b'%PDF-1.7\nprivate')

    def test_private_upload_is_outside_public_media(self):
        self.assertTrue(
            str(self.product.digital_file.path).startswith(str(settings.PRIVATE_MEDIA_ROOT))
        )
        self.assertFalse((Path(settings.MEDIA_ROOT) / self.product.digital_file.name).exists())

    def test_csrf_and_frame_policy(self):
        client = Client(enforce_csrf_checks=True)
        self.signin(client=client)
        self.assertEqual(
            client.post(
                reverse('payments:initiate_checkout'), {'product_id': self.product.pk}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(reverse('accounts:creator_profile', args=[self.creator.slug]))[
                'X-Frame-Options'
            ],
            'SAMEORIGIN',
        )
        self.assertEqual(
            self.client.get(reverse('accounts:buyer_signin'))['X-Frame-Options'], 'DENY'
        )

    def test_all_templates_compile(self):
        for path in Path(settings.BASE_DIR / 'apps').glob('*/templates/**/*'):
            if path.is_file():
                relative = str(path).split('/templates/', 1)[1]
                with self.subTest(template=relative):
                    get_template(relative)

    def test_all_dashboard_pages_render_with_records(self):
        self.client.force_login(self.user)
        for name, args in [
            ('analytics:dashboard_root', []),
            ('analytics:earnings', []),
            ('analytics:payouts', []),
            ('analytics:audience', []),
            ('analytics:analytics', []),
            ('accounts:settings_dashboard', []),
            ('accounts:kyc_onboarding', []),
            ('products:tier_list', []),
            ('products:product_list', []),
            ('products:membership_edit', [self.tier.pk]),
            ('products:product_edit', [self.product.pk]),
            ('content:post_list', []),
            ('chat:inbox', []),
        ]:
            with self.subTest(page=name):
                response = self.client.get(reverse(name, args=args))
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, 'cdn.tailwindcss.com')

    def test_buyer_library_and_chat_render_with_pending_and_confirmed_purchases(self):
        self.signin()
        self.txn(confirmed=True, product=self.product)
        self.txn(tier=self.tier)
        for name, args in [
            ('accounts:buyer_settings', []),
            ('chat:buyer_chat', [self.creator.slug]),
        ]:
            self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 200)

    def test_paywall_queries_do_not_grow_per_post(self):
        Post.objects.bulk_create(
            [
                Post(creator=self.creator, tier=self.tier, title=f'Post {i}', body='secret')
                for i in range(25)
            ]
        )
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        self.signin()
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(
                reverse('accounts:creator_profile', args=[self.creator.slug])
            )
        self.assertEqual(response.status_code, 200)
        self.assertLess(len(queries), 17)

    def test_financial_admin_cannot_forge_or_delete_records(self):
        from django.contrib import admin
        from django.test import RequestFactory

        from apps.analytics.models import Payout

        request = RequestFactory().get('/')
        request.user = self.user
        for model in [Transaction, Payout]:
            policy = admin.site._registry[model]
            self.assertFalse(policy.has_add_permission(request))
            self.assertFalse(policy.has_delete_permission(request))
            self.assertIn('status', policy.get_readonly_fields(request))

    def test_rendered_javascript_and_handlers_have_valid_syntax(self):
        import shutil
        import subprocess
        from html.parser import HTMLParser

        if not shutil.which('node'):
            self.skipTest('Node is required for frontend syntax checks.')

        class Scripts(HTMLParser):
            def __init__(self):
                super().__init__()
                self.inside = False
                self.scripts = []
                self.handlers = []

            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if (
                    tag == 'script'
                    and 'src' not in attrs
                    and attrs.get('type', '').lower()
                    in {'', 'module', 'text/javascript', 'application/javascript'}
                ):
                    self.inside = True
                    self.scripts.append('')
                self.handlers.extend(
                    value
                    for name, value in attrs.items()
                    if name.startswith('on') or name.startswith('hx-on')
                )

            def handle_endtag(self, tag):
                if tag == 'script':
                    self.inside = False

            def handle_data(self, data):
                if self.inside:
                    self.scripts[-1] += data

        self.client.force_login(self.user)
        self.signin()
        pages = [
            reverse('accounts:creator_profile', args=[self.creator.slug]),
            reverse('accounts:settings_dashboard'),
            reverse('products:tier_list'),
            reverse('products:product_list'),
            reverse('content:post_list'),
            reverse('chat:buyer_chat', args=[self.creator.slug]),
            reverse('analytics:payouts'),
            reverse('accounts:buyer_settings'),
        ]
        for page in pages:
            parser = Scripts()
            parser.feed(self.client.get(page).content.decode())
            code = (
                '\n'.join(parser.scripts)
                + '\n'
                + '\n'.join('(()=>{' + handler + '});' for handler in parser.handlers)
            )
            result = subprocess.run(
                ['node', '--check', '-'], input=code, text=True, capture_output=True
            )
            self.assertEqual(result.returncode, 0, f'{page}: {result.stderr}')
