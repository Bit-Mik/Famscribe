from pathlib import PurePosixPath
from unittest.mock import Mock, patch

from django.core.exceptions import SuspiciousFileOperation
from django.core.files.base import ContentFile
from django.test import SimpleTestCase, override_settings

from apps.accounts.models import Creator
from apps.common.storage import PrivateS3Storage
from apps.content.models import Post
from apps.products.models import DigitalProduct, MembershipTier


class CloudUploadIsolationTests(SimpleTestCase):
    def setUp(self):
        super().setUp()
        self.objects = {}
        self.storage = PrivateS3Storage(
            access_key='fixture-access-key',
            secret_key='fixture-secret-key',
            bucket_name='fixture-bucket',
            endpoint_url='https://storage.invalid',
        )
        self.storage._bucket = Mock()
        self.storage._bucket.Object.side_effect = lambda key: Mock(
            upload_fileobj=lambda content, **kwargs: self.objects.__setitem__(key, content.read())
        )
        self.storage.exists = Mock(side_effect=lambda key: key in self.objects)

    def test_same_filename_uploads_preserve_both_creators_files_for_every_upload_field(self):
        fields = (
            (Creator, 'profile_picture'),
            (Creator, 'banner_image'),
            (Creator, 'kyc_id_document'),
            (Post, 'media_file'),
            (MembershipTier, 'cover_image'),
            (DigitalProduct, 'cover_image'),
            (DigitalProduct, 'preview_image'),
            (DigitalProduct, 'digital_file'),
        )
        for model, field_name in fields:
            with self.subTest(model=model.__name__, field=field_name):
                field = model._meta.get_field(field_name)
                name = field.generate_filename(model(), 'shared.pdf')
                first = self.storage.save(name, ContentFile(b'first creator'), field.max_length)
                second = self.storage.save(name, ContentFile(b'second creator'), field.max_length)
                self.assertNotEqual(first, second)
                self.assertEqual(self.objects[first], b'first creator')
                self.assertEqual(self.objects[second], b'second creator')
                self.assertTrue(PurePosixPath(first).is_relative_to(PurePosixPath(name).parent))
                self.assertEqual(PurePosixPath(first).name, 'shared.pdf')
                self.assertEqual(PurePosixPath(first).suffix, '.pdf')
                self.assertLessEqual(len(first), field.max_length)

    def test_overlapping_uploads_choose_different_keys_before_either_object_exists(self):
        self.storage.exists.return_value = False
        first = self.storage.get_available_name('digital_products/shared.pdf', max_length=100)
        second = self.storage.get_available_name('digital_products/shared.pdf', max_length=100)
        self.assertNotEqual(first, second)

    @override_settings(AWS_S3_FILE_OVERWRITE=True)
    def test_private_cloud_storage_disables_overwrite_by_default(self):
        self.assertFalse(PrivateS3Storage().file_overwrite)

    def test_new_upload_does_not_replace_an_existing_legacy_key(self):
        name = 'digital_products/shared.pdf'
        self.objects[name] = b'legacy creator file'
        saved = self.storage.save(name, ContentFile(b'new creator file'), max_length=100)
        self.assertNotEqual(saved, name)
        self.assertEqual(self.objects[name], b'legacy creator file')
        self.assertEqual(self.objects[saved], b'new creator file')
        self.assertEqual(self.storage.url(name), '/media/' + name)

    def test_an_existing_generated_key_is_not_overwritten_even_if_randomness_collides(self):
        with patch('apps.common.storage.uuid4', return_value=Mock(hex='a' * 32)):
            first = self.storage.save('digital_products/shared.pdf', ContentFile(b'first'))
            second = self.storage.save('digital_products/shared.pdf', ContentFile(b'second'))
        self.assertNotEqual(first, second)
        self.assertEqual(self.objects[first], b'first')
        self.assertEqual(self.objects[second], b'second')

    def test_long_filenames_keep_the_extension_within_the_field_limit(self):
        saved = self.storage.save(
            'digital_products/' + 'a' * 120 + '.pdf', ContentFile(b'fixture'), max_length=100
        )
        self.assertTrue(saved.endswith('.pdf'))
        self.assertLessEqual(len(saved), 100)

    def test_unique_names_still_reject_path_traversal(self):
        with self.assertRaises(SuspiciousFileOperation):
            self.storage.save('digital_products/../shared.pdf', ContentFile(b'fixture'))
