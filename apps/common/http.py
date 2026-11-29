"""Shared parsing for form and JSON HTTP requests."""

import json

from django.core.exceptions import ValidationError
from django.http import HttpResponse, JsonResponse
from django.utils.cache import add_never_cache_headers

from apps.common.r2_budget import R2BudgetExceeded
from apps.common.security import buyer_email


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
