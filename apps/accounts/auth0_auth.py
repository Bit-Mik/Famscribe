"""Compatibility for the original Auth0 provider import path."""

from apps.accounts.authentication.auth0 import (
    authorization_url,
    enabled,
    exchange_code,
    finish_pending_link,
    issuer,
    link_identity,
    logout_url,
)

__all__ = [
    'authorization_url',
    'enabled',
    'exchange_code',
    'finish_pending_link',
    'issuer',
    'link_identity',
    'logout_url',
]
