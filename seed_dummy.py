import os
import django

# Setup Django environment
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'famscribe_project.settings')
django.setup()
from django.conf import settings
if settings.IS_PRODUCTION:
    raise RuntimeError("Demo seeding is disabled in production.")

from django.contrib.auth import get_user_model
from apps.accounts.models import Creator
from apps.products.models import MembershipTier
import random

User = get_user_model()

# Dummy data
creators_data = [
    {
        "username": "creator_alice",
        "email": "alice@example.com",
        "first_name": "Alice",
        "last_name": "Wonder",
        "slug": "alice",
        "bio": "I create amazing digital art and tutorials.",
        "tier_title": "Art Supporter",
        "tier_price": 49900
    },
    {
        "username": "creator_bob",
        "email": "bob@example.com",
        "first_name": "Bob",
        "last_name": "Builder",
        "slug": "bob",
        "bio": "Tech reviews, coding tutorials, and unboxings.",
        "tier_title": "Code VIP",
        "tier_price": 99900
    },
    {
        "username": "creator_charlie",
        "email": "charlie@example.com",
        "first_name": "Charlie",
        "last_name": "Chaplin",
        "slug": "charlie",
        "bio": "Silent comedy sketches and short films.",
        "tier_title": "Film Buff",
        "tier_price": 29900
    },
    {
        "username": "creator_diana",
        "email": "diana@example.com",
        "first_name": "Diana",
        "last_name": "Prince",
        "slug": "diana",
        "bio": "Fitness coaching and workout plans.",
        "tier_title": "Fitness Pro",
        "tier_price": 149900
    },
]

for data in creators_data:
    # Create or get user
    user, created = User.objects.get_or_create(
        username=data["username"],
        defaults={
            "email": data["email"],
            "first_name": data["first_name"],
            "last_name": data["last_name"]
        }
    )
    if created:
        user.set_unusable_password()
        user.save()

    # The Creator profile is automatically created via signals (usually), 
    # but we can fetch it or create it. Let's make sure it exists.
    creator, _ = Creator.objects.get_or_create(
        user=user,
        defaults={
            "slug": data["slug"],
            "bio": data["bio"]
        }
    )
    # Update fields in case it already existed via signal
    # Existing profiles remain untouched.
    if created:
        creator.slug = data["slug"]
        creator.bio = data["bio"]
        creator.save()

    # Add a membership tier so they appear on Explore page
    MembershipTier.objects.get_or_create(
        creator=creator,
        title=data["tier_title"],
        defaults={
            "price_in_paise": data["tier_price"],
            "description": "Exclusive perks and behind the scenes access.",
            "is_active": True
        }
    )
    
print("Successfully seeded dummy users and creators.")
