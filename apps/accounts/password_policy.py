"""Compatibility for callers of the original password-check policy module."""

from apps.accounts.authentication.passwords import password_rules

__all__ = ['password_rules']
