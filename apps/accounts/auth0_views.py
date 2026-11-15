"""Compatibility for the original Auth0 route module."""

from apps.accounts.authentication.auth0_views import callback_view, start_view

__all__ = ['callback_view', 'start_view']
