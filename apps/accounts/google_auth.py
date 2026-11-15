"""Compatibility for the original Google provider import path."""

from apps.accounts.authentication.google import (
    CERTS_URL,
    CertificateResponse,
    authorization_url,
    certificate_request,
    enabled,
    exchange_code,
    finish_pending_link,
    link_identity,
)
from apps.accounts.authentication.policies import creator_eligible as eligible

__all__ = [
    'CERTS_URL',
    'CertificateResponse',
    'authorization_url',
    'certificate_request',
    'enabled',
    'exchange_code',
    'finish_pending_link',
    'link_identity',
    'eligible',
]
