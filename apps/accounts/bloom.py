"""Compatibility for page-address validation; the retired Bloom filter stays removed."""

from apps.accounts.page_addresses import RESERVED_SLUGS, is_slug_available

__all__ = ['RESERVED_SLUGS', 'is_slug_available']
