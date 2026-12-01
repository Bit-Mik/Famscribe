from django.http import JsonResponse
from django.test import Client, RequestFactory, override_settings
from django.urls import resolve, reverse

from apps.common.api import ApiErrorMiddleware
from apps.common.test_support import ProjectTestCase


class VersionedApiTests(ProjectTestCase):
    def setUp(self):
        super().setUp()
        self.checkout = reverse('api_v1:payments:initiate_checkout')

    def test_authentication_method_and_csrf_errors_are_json(self):
        response = self.client.post(self.checkout)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()['code'], 'authentication_required')
        self.assertTrue(response.json()['signin_required'])

        response = self.client.get(self.checkout)
        self.assertEqual(response.status_code, 405)
        self.assertEqual(response.headers['Allow'], 'POST')
        self.assertEqual(response.json()['code'], 'method_not_allowed')

        response = Client(enforce_csrf_checks=True).post(self.checkout)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()['code'], 'forbidden')
        self.assertIn('no-store', response.headers['Cache-Control'])

    @override_settings(DEBUG=True)
    def test_invalid_and_missing_checkout_data_return_safe_errors(self):
        self.signin()
        response = self.client.post(self.checkout, '{', content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['code'], 'invalid_request')

        response = self.client.post(self.checkout, {'product_id': 9_999_999})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()['code'], 'not_found')
        self.assertEqual(self.client.get('/api/v1/missing/').json()['code'], 'not_found')

    def test_payment_routes_share_the_legacy_handlers(self):
        for endpoint, legacy in (
            ('initiate_checkout', 'payments:initiate_checkout'),
            ('verify_payment', 'payments:verify_payment'),
            ('fund_wallet', 'wallet:fund'),
        ):
            with self.subTest(endpoint=endpoint):
                self.assertIs(
                    resolve(reverse(f'api_v1:payments:{endpoint}')).func,
                    resolve(reverse(legacy)).func,
                )

    def test_internal_api_error_is_generic(self):
        middleware = ApiErrorMiddleware(
            lambda request: JsonResponse({'error': 'Internal diagnostic detail'}, status=500)
        )
        response = middleware(RequestFactory().get(self.checkout))
        self.assertEqual(response.status_code, 500)
        self.assertContains(response, 'internal_error', status_code=500)
        self.assertNotContains(response, 'Internal diagnostic detail', status_code=500)
