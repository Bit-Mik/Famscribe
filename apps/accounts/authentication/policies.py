"""Account eligibility is independent of the authentication provider."""


def member_eligible(user):
    creator = getattr(user, 'creator_profile', None) if user else None
    return bool(
        user
        and user.is_active
        and not user.is_staff
        and not user.is_superuser
        and (creator is None or not creator.closed_at and not creator.signup_pending)
    )


def creator_eligible(user):
    creator = getattr(user, 'creator_profile', None)
    return bool(
        user.is_active
        and not user.is_staff
        and not user.is_superuser
        and creator
        and not creator.closed_at
        and not creator.signup_pending
    )
