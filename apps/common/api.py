"""Uniform errors for the versioned JSON API, including Django-generated failures."""

import json

from django.http import JsonResponse
from django.utils.cache import add_never_cache_headers

ERRORS = {
    400: ('invalid_request', 'The request is invalid.'),
    401: ('authentication_required', 'Sign in to continue.'),
    403: ('forbidden', 'You do not have permission to complete this request.'),
    404: ('not_found', 'The requested resource could not be found.'),
    405: ('method_not_allowed', 'This request method is unavailable.'),
    409: ('conflict', 'The request conflicts with the current state.'),
    413: ('request_too_large', 'The request is too large.'),
    429: ('rate_limited', 'Please wait before trying again.'),
    500: ('internal_error', 'Something went wrong. Please try again shortly.'),
    503: ('unavailable', 'This service is temporarily unavailable.'),
}


class ApiErrorMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        status = response.status_code
        if not request.path_info.startswith('/api/') or status < 400:
            return response

        code, message = ERRORS.get(status, ERRORS[500] if status >= 500 else ERRORS[400])
        payload = {'error': message}
        if (
            (status < 500 or status == 503)
            and not response.streaming
            and response.get('Content-Type', '').split(';', 1)[0] == 'application/json'
        ):
            try:
                data = json.loads(response.content)
            except (ValueError, UnicodeError):
                data = None
            if isinstance(data, dict) and isinstance(data.get('error'), str):
                payload = data
        payload['code'] = code
        error_response = JsonResponse(
            payload,
            status=status,
            headers={
                name: value
                for name, value in response.headers.items()
                if name.lower() not in {'content-type', 'content-length', 'content-encoding'}
            },
        )
        error_response.cookies = response.cookies
        add_never_cache_headers(error_response)
        return error_response
