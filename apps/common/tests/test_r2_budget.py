from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from io import BytesIO
from threading import Barrier
from unittest.mock import patch

from botocore.awsrequest import AWSResponse
from botocore.config import Config
from botocore.exceptions import EndpointConnectionError
from django.core.files.base import ContentFile
from django.db import connections, transaction
from django.test import RequestFactory, TransactionTestCase, override_settings, skipUnlessDBFeature
from urllib3.response import HTTPResponse

from apps.common import r2_budget
from apps.common.media_delivery import serve_file
from apps.common.models import R2BucketBudget, R2StoredObject
from apps.common.storage import BudgetedR2Storage


class R2BudgetTests(TransactionTestCase):
    databases = {'default', 'r2_budget'}

    def setUp(self):
        super().setUp()
        self.storage = BudgetedR2Storage(
            access_key='fixture-access-key',
            secret_key='fixture-secret-key',
            bucket_name='fixture-bucket',
            endpoint_url='https://fixture.r2.cloudflarestorage.com',
            region_name='auto',
            client_config=Config(
                s3={'addressing_style': 'path'}, retries={'total_max_attempts': 1}
            ),
        )
        self.requests = []
        self.bucket_object = False
        self.bucket_multipart = False
        self.fail_upload = False
        client = self.storage.connection.meta.client
        mocked_send = patch.object(client._endpoint.http_session, 'send', side_effect=self.send)
        self.addCleanup(mocked_send.stop)
        mocked_send.start()

    def send(self, request):
        self.requests.append(request)
        status = 200
        payload = b''
        headers = {}
        if 'list-type=2' in request.url:
            entry = '<Contents><Key>untracked</Key></Contents>' if self.bucket_object else ''
            payload = f'<ListBucketResult>{entry}</ListBucketResult>'.encode()
        elif '?uploads' in request.url:
            entry = (
                '<Upload><Key>pending</Key><UploadId>id</UploadId></Upload>'
                if self.bucket_multipart
                else ''
            )
            payload = f'<ListMultipartUploadsResult>{entry}</ListMultipartUploadsResult>'.encode()
        elif request.method == 'HEAD':
            status = 404
        elif request.method == 'GET':
            payload = b'abc'
            if request.headers.get('Range') == b'bytes=1-2':
                status, payload = 206, payload[1:]
                headers['Content-Range'] = 'bytes 1-2/3'
        elif request.method == 'PUT' and self.fail_upload:
            raise EndpointConnectionError(endpoint_url=request.url)
        return AWSResponse(
            request.url,
            status,
            {'Content-Length': str(len(payload)), **headers},
            HTTPResponse(body=BytesIO(payload), preload_content=False),
        )

    def test_enrollment_bills_checks_and_blocks_preexisting_data(self):
        with self.assertRaises(r2_budget.R2BudgetExceeded):
            self.storage.open('old.pdf')
        self.assertEqual(self.requests, [])
        self.bucket_object = True
        with self.assertRaisesMessage(r2_budget.R2BudgetExceeded, 'empty R2 bucket'):
            self.storage.verify_empty_bucket()
        self.bucket_object = False
        self.bucket_multipart = True
        with self.assertRaisesMessage(r2_budget.R2BudgetExceeded, 'no pending uploads'):
            self.storage.verify_empty_bucket()
        self.bucket_multipart = False
        self.storage.verify_empty_bucket()
        self.storage.verify_empty_bucket()
        budget = R2BucketBudget.objects.get()
        self.assertTrue(budget.verified_empty)
        self.assertEqual(list(budget.operations_by_day.values()), [[5, 0]])
        self.assertEqual(len(self.requests), 5)

    @override_settings(R2_BUDGET_LIMITS={'bytes': 3, 'class_a': 4, 'class_b': 5})
    def test_put_get_and_delete_obey_the_caps_before_sending(self):
        self.storage.verify_empty_bucket()
        name = self.storage.save('digital_products/file.txt', ContentFile(b'abc'))
        put = self.requests[-1]
        self.assertEqual(put.method, 'PUT')
        self.assertEqual(put.headers['If-None-Match'], b'*')
        self.assertEqual(put.headers['x-amz-storage-class'], b'STANDARD')
        with self.assertRaisesMessage(r2_budget.R2BudgetExceeded, 'storage is full'):
            self.storage.save('other.txt', ContentFile(b'x'))
        self.assertEqual(self.requests[-1].method, 'HEAD')

        with self.storage.open(name) as file:
            self.assertEqual(file.read(), b'abc')
        self.storage.delete(name)
        self.assertFalse(R2StoredObject.objects.exists())
        self.assertEqual(R2BucketBudget.objects.get().stored_bytes, 0)
        name = self.storage.save('replacement.txt', ContentFile(b'abc'))
        self.storage.delete(name)
        with self.assertRaisesMessage(r2_budget.R2BudgetExceeded, 'request limit'):
            self.storage.save('excess.txt', ContentFile(b'abc'))
        self.assertEqual(self.requests[-1].method, 'HEAD')
        self.assertEqual(R2BucketBudget.objects.get().stored_bytes, 0)
        sent = len(self.requests)
        with self.assertRaisesMessage(r2_budget.R2BudgetExceeded, 'request limit'):
            self.storage.open(name)
        self.assertEqual(len(self.requests), sent)

    def test_uncertain_upload_and_outer_rollback_stay_charged(self):
        self.storage.verify_empty_bucket()
        self.fail_upload = True
        with self.assertRaises(EndpointConnectionError), transaction.atomic():
            self.storage.save('file.txt', ContentFile(b'abc'))
        budget = R2BucketBudget.objects.get()
        self.assertEqual(budget.stored_bytes, 3)
        self.assertEqual(list(budget.operations_by_day.values()), [[3, 1]])
        key = R2StoredObject.objects.get().key
        sent = len(self.requests)
        with self.assertRaises(r2_budget.R2BudgetExceeded):
            self.storage.delete(key)
        self.assertEqual(len(self.requests), sent)

    @override_settings(R2_BUDGET_LIMITS={'class_b': 1})
    def test_http_range_streams_one_budgeted_object_request(self):
        self.storage.verify_empty_bucket()
        sent = len(self.requests)
        request = RequestFactory().get('/media/video.mp4', HTTP_RANGE='bytes=1-2')
        response = serve_file(request, self.storage, 'video.mp4', content_type='video/mp4')
        self.assertEqual(response.status_code, 206)
        self.assertEqual(response['Content-Range'], 'bytes 1-2/3')
        self.assertEqual(response.file_to_stream.tell(), 0)
        self.assertEqual(b''.join(response.streaming_content), b'bc')
        response.close()
        self.assertEqual(len(self.requests), sent + 1)
        self.assertEqual(self.requests[-1].headers['Range'], b'bytes=1-2')
        with self.assertRaisesMessage(r2_budget.R2BudgetExceeded, 'request limit'):
            serve_file(request, self.storage, 'video.mp4', content_type='video/mp4')
        self.assertEqual(len(self.requests), sent + 1)

    @patch.object(r2_budget, 'MAX_CLASS_B', 1)
    def test_operation_limits_roll_over_without_a_calendar_month_reset(self):
        day = datetime(2025, 1, 20, tzinfo=UTC)
        self.storage.verify_empty_bucket()
        with patch.object(r2_budget.timezone, 'now', return_value=day):
            self.storage.exists('file.txt')
        with (
            patch.object(r2_budget.timezone, 'now', return_value=day + timedelta(days=31)),
            self.assertRaises(r2_budget.R2BudgetExceeded),
        ):
            self.storage.exists('file.txt')
        with patch.object(r2_budget.timezone, 'now', return_value=day + timedelta(days=32)):
            self.assertFalse(self.storage.exists('file.txt'))

    @skipUnlessDBFeature('has_select_for_update')
    @patch.object(r2_budget, 'MAX_BYTES', 3)
    def test_concurrent_workers_cannot_reserve_the_same_space(self):
        self.storage.verify_empty_bucket()
        barrier = Barrier(2)
        bucket = self.storage.budget_bucket

        def reserve(key):
            try:
                barrier.wait(timeout=5)
                r2_budget.reserve_request(bucket, class_a=True, upload=(key, 3))
                return True
            except r2_budget.R2BudgetExceeded:
                return False
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as workers:
            self.assertEqual(sorted(workers.map(reserve, ('a', 'b'))), [False, True])
        self.assertEqual(R2BucketBudget.objects.get().stored_bytes, 3)
