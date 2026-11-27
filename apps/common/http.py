"""Shared parsing for form and JSON HTTP requests."""

import json

from django.core.exceptions import ValidationError
from django.utils.cache import add_never_cache_headers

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
