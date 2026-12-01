from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.accounts.authentication.accounts import member_account
from apps.accounts.models import Creator
from apps.accounts.page_addresses import suggest_page_address


@transaction.atomic
def create_creator_profile(email, *, name, address, bio, automatic_address):
    user = member_account(email)
    if not user:
        raise ValidationError(
            'This account needs review before a creator page can be added. Contact support.'
        )
    user = User.objects.select_for_update().get(pk=user.pk)
    existing = Creator.objects.filter(user=user).first()
    if existing:
        if existing.closed_at or existing.signup_pending:
            raise ValidationError(
                'This creator page is unavailable. Contact support before starting another page.'
            )
        return user

    user.first_name, _, user.last_name = name.partition(' ')
    user.save(update_fields=['first_name', 'last_name'])
    for attempt in range(3):
        try:
            with transaction.atomic():
                Creator.objects.create(user=user, slug=address, bio=bio)
            return user
        except IntegrityError:
            if (
                not automatic_address
                or attempt == 2
                or not Creator.objects.filter(slug=address).exists()
            ):
                raise
            address = suggest_page_address(name)
