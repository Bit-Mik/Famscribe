"""Compatibility for the authentication module used before the package move."""

from apps.accounts.authentication.sessions import creator_session
from apps.accounts.authentication.views import (
    creator_email_view,
    google_callback_view,
    google_start_view,
    password_check_view,
)

__all__ = [
    'creator_session',
    'creator_email_view',
    'google_callback_view',
    'google_start_view',
    'password_check_view',
]
