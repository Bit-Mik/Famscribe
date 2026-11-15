"""Compatibility for the original public-offer views module."""

from apps.accounts.views.offers import membership_detail_view, post_detail_view, post_link

__all__ = ['membership_detail_view', 'post_detail_view', 'post_link']
