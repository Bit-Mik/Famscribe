from django.urls import reverse

from apps.common.test_support import ProjectTestCase


class MediaDeliveryTests(ProjectTestCase):
    def test_range_download_uses_the_existing_product_entitlement_check(self):
        path = reverse('products:download_product', args=[self.product.pk])
        self.assertEqual(self.client.get(path, HTTP_RANGE='bytes=0-3').status_code, 403)
        self.txn(confirmed=True, product=self.product)
        self.signin()
        with self.product.digital_file.open('rb') as file:
            data = file.read()
        for header, start, end in (
            ('bytes=0-3', 0, 3),
            ('bytes=4-', 4, len(data) - 1),
            ('bytes=-3', len(data) - 3, len(data) - 1),
            ('bytes=-9999', 0, len(data) - 1),
        ):
            with self.subTest(header=header):
                response = self.client.get(path, HTTP_RANGE=header)
                self.assertEqual(response.status_code, 206)
                self.assertEqual(response['Content-Range'], f'bytes {start}-{end}/{len(data)}')
                self.assertEqual(response['Content-Length'], str(end - start + 1))
                self.assertEqual(response['Cache-Control'], 'private, no-store')
                self.assertEqual(b''.join(response.streaming_content), data[start : end + 1])
        for header in ('bytes=9999-', 'bytes=-00', 'bytes=4-2', 'bytes=0-1,5-6'):
            with self.subTest(header=header):
                response = self.client.get(path, HTTP_RANGE=header)
                self.assertEqual(response.status_code, 416)
                self.assertEqual(response['Content-Range'], f'bytes */{len(data)}')
        head = self.client.head(path, HTTP_RANGE='bytes=0-3')
        self.assertEqual(head.status_code, 200)
        self.assertEqual(head['Content-Length'], str(len(data)))
