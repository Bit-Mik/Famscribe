from django.contrib.auth.models import User
from django.contrib.auth.password_validation import get_default_password_validators
from django.core.exceptions import ValidationError


def password_rules(password='', username='', email=''):
    user = User(username=username, email=email)
    labels = {
        'UserAttributeSimilarityValidator': 'Different from your username and email',
        'MinimumLengthValidator': 'At least {length} characters',
        'CommonPasswordValidator': 'Not a commonly used password',
        'NumericPasswordValidator': 'Includes something other than numbers',
    }
    rules = []
    for validator in get_default_password_validators():
        name = type(validator).__name__
        label = labels.get(name, str(validator.get_help_text())).format(
            length=getattr(validator, 'min_length', 8)
        )
        satisfied = bool(password)
        try:
            validator.validate(password, user)
        except ValidationError:
            satisfied = False
        rules.append({'id': name, 'label': label, 'satisfied': satisfied})
    return rules
