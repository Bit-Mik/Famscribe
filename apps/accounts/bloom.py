"""Legacy Bloom helper; public slug availability always confirms against the database."""

import hashlib
import math
import threading
from typing import Optional


# ── Reserved Slugs ──────────────────────────────────────────────
# These slugs map to system URLs and must never be available
# for creator registration, regardless of database state.
RESERVED_SLUGS = frozenset({
    'admin', 'dashboard', 'explore', 'login', 'logout', 'signup',
    'register', 'settings', 'api', 'static', 'media', 'help',
    'support', 'about', 'terms', 'privacy', 'contact', 'blog',
    'shop', 'store', 'chat', 'messages', 'notifications',
    'analytics', 'kyc', 'payments', 'search', 'feed', 'home',
    'creator', 'creators', 'user', 'users', 'account', 'accounts',
    'profile', 'profiles', 'famscribe', 'www', 'mail', 'email',
    'billing', 'subscriptions', 'membership', 'memberships',
    'earnings', 'payouts', 'audience', 'posts', 'content',
})


class SlugBloomFilter:
    """
    A memory-efficient Bloom filter for creator slug uniqueness checking.

    Parameters:
        expected_items (int): Expected number of slugs to store.
        false_positive_rate (float): Desired false positive probability.
    """

    def __init__(self, expected_items: int = 10_000, false_positive_rate: float = 0.001):
        # Calculate optimal bit array size and number of hash functions
        self.size = self._optimal_size(expected_items, false_positive_rate)
        self.num_hashes = self._optimal_hashes(self.size, expected_items)
        self.bit_array = bytearray(math.ceil(self.size / 8))
        self._count = 0

    @staticmethod
    def _optimal_size(n: int, p: float) -> int:
        """Calculate optimal bit array size: m = -(n * ln(p)) / (ln(2)^2)"""
        if n <= 0:
            return 1024
        m = -(n * math.log(p)) / (math.log(2) ** 2)
        return max(int(m), 1024)

    @staticmethod
    def _optimal_hashes(m: int, n: int) -> int:
        """Calculate optimal number of hash functions: k = (m/n) * ln(2)"""
        if n <= 0:
            return 3
        k = (m / n) * math.log(2)
        return max(int(k), 1)

    def _get_hash_values(self, item: str) -> list[int]:
        """
        Generate k hash values using double-hashing with SHA-256 and MD5.
        This avoids needing external C extensions like mmh3.
        """
        # Normalize: lowercase, strip whitespace
        item = item.lower().strip()
        h1 = int(hashlib.sha256(item.encode('utf-8')).hexdigest(), 16)
        h2 = int(hashlib.md5(item.encode('utf-8')).hexdigest(), 16)
        return [(h1 + i * h2) % self.size for i in range(self.num_hashes)]

    def add(self, item: str) -> None:
        """Add a slug to the filter."""
        for pos in self._get_hash_values(item):
            byte_index = pos // 8
            bit_index = pos % 8
            self.bit_array[byte_index] |= (1 << bit_index)
        self._count += 1

    def might_contain(self, item: str) -> bool:
        """
        Check if a slug *might* be in the filter.

        Returns:
            False → DEFINITELY not taken (safe to use)
            True  → PROBABLY taken (verify with DB query)
        """
        for pos in self._get_hash_values(item):
            byte_index = pos // 8
            bit_index = pos % 8
            if not (self.bit_array[byte_index] & (1 << bit_index)):
                return False
        return True

    @property
    def count(self) -> int:
        return self._count


# ── Global Singleton ────────────────────────────────────────────
# Lazy-initialized, thread-safe Bloom filter instance.

_bloom_filter: Optional[SlugBloomFilter] = None
_bloom_lock = threading.Lock()


def get_slug_bloom_filter() -> SlugBloomFilter:
    """
    Return the global Bloom filter, creating and pre-loading it
    from the database on first access.
    """
    global _bloom_filter

    if _bloom_filter is not None:
        return _bloom_filter

    with _bloom_lock:
        # Double-check inside the lock
        if _bloom_filter is not None:
            return _bloom_filter

        from apps.accounts.models import Creator

        # Count existing slugs to size the filter appropriately
        existing_count = Creator.objects.count()
        # Size for 10x current count (room to grow) with a floor of 1000
        capacity = max(existing_count * 10, 1_000)

        bf = SlugBloomFilter(expected_items=capacity, false_positive_rate=0.001)

        # Pre-load all existing slugs
        for slug in Creator.objects.values_list('slug', flat=True).iterator():
            bf.add(slug)

        # Pre-load reserved slugs
        for slug in RESERVED_SLUGS:
            bf.add(slug)

        _bloom_filter = bf

    return _bloom_filter


def is_slug_available(slug: str) -> dict:
    """
    Check if a slug/username is available.

    Returns a dict with:
        - available (bool): Whether the slug can be claimed.
        - reason (str): Human-readable explanation if unavailable.

    Flow:
        1. Reject empty / too-short slugs.
        2. Reject reserved system slugs.
        3. Check the Bloom filter (O(1)).
           - If the filter says "not present" → DEFINITELY available.
           - If the filter says "maybe present" → fall back to DB query.
    """
    from django.utils.text import slugify as django_slugify
    from apps.accounts.models import Creator

    # Normalize
    slug = slug.lower().strip()
    clean_slug = django_slugify(slug)

    if not clean_slug:
        return {'available': False, 'reason': 'Username cannot be empty.'}

    if len(clean_slug) < 3:
        return {'available': False, 'reason': 'Username must be at least 3 characters.'}

    if len(clean_slug) > 50:
        return {'available': False, 'reason': 'Username must be 50 characters or fewer.'}

    # Check reserved names (instant, no DB)
    if clean_slug in RESERVED_SLUGS:
        return {'available': False, 'reason': 'This username is reserved.'}

    exists = Creator.objects.filter(slug=clean_slug).exists()
    return {'available': not exists, 'reason': 'This username is already taken.' if exists else 'Username is available!'}


def register_slug(slug: str) -> None:
    """
    Call this after a new Creator is saved to add their slug
    to the Bloom filter for future lookups.
    """
    bf = get_slug_bloom_filter()
    bf.add(slug.lower().strip())
