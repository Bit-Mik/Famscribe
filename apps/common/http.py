"""Shared parsing for form and JSON HTTP requests."""

import json

from django.core.exceptions import ValidationError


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
