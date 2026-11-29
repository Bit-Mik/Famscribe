"""Shared parsing for form and JSON HTTP requests."""

import json
from base64 import b64encode
from secrets import compare_digest

from django.conf import settings
from django.core.exceptions import ValidationError
from django.http import HttpResponse, JsonResponse
from django.utils.cache import add_never_cache_headers

from apps.common.r2_budget import R2BudgetExceeded
from apps.common.security import buyer_email


class StagingAccessMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        self.credentials = b64encode(f'staging:{settings.STAGING_ACCESS_PASSWORD}'.encode())

    def __call__(self, request):
        if request.path_info in ('/health/live/', '/health/ready/'):
            return self.get_response(request)
        scheme, _, credentials = request.headers.get('Authorization', '').partition(' ')
        if scheme.lower() == 'basic' and compare_digest(credentials.encode(), self.credentials):
            return self.get_response(request)
        response = HttpResponse('Staging access required.', status=401, content_type='text/plain')
        response['WWW-Authenticate'] = 'Basic realm="Famscribe staging"'
        add_never_cache_headers(response)
        return response


class PrivateResponseMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        # File delivery sets its own public or entitlement-protected cache policy.
        if not response.streaming and (request.user.is_authenticated or buyer_email(request)):
            add_never_cache_headers(response)
        return response

    def process_exception(self, request, exception):
        if isinstance(exception, R2BudgetExceeded):
            message = str(exception)
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                response = JsonResponse({'success': False, 'error': message}, status=503)
            else:
                response = HttpResponse(message, status=503, content_type='text/plain')
            add_never_cache_headers(response)
            return response
        return None


def request_data(request):
    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        if request.content_type == 'application/json':
            raise ValidationError('Invalid JSON request.')
        data = request.POST
    if not hasattr(data, 'get'):
        raise ValidationError('Invalid request.')
    return data
