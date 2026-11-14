from apps.common.security import buyer_email


def identity(request):
    return {'verified_buyer_email': buyer_email(request)}
