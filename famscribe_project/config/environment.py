import os
import secrets
from tempfile import mkstemp

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv


def load_environment(base_dir):
    environment = os.environ.get('APP_ENV', 'development')
    if environment != 'production' and os.environ.get('LOAD_DOTENV', 'True').lower() == 'true':
        load_dotenv(base_dir / '.env')
    return environment


def secret_key(base_dir, *, production):
    configured = os.environ.get('SECRET_KEY')
    if configured:
        return configured
    if production:
        raise ImproperlyConfigured('SECRET_KEY must be configured in production.')
    path = base_dir / '.dev-secret'
    try:
        if not path.exists():
            # Publish a complete, private key even when two local processes start together.
            descriptor, temporary_path = mkstemp(prefix='.dev-secret-', suffix='.env', dir=base_dir)
            try:
                with os.fdopen(descriptor, 'w', encoding='utf-8') as temporary:
                    temporary.write(secrets.token_urlsafe(64))
                try:
                    os.link(temporary_path, path)
                except FileExistsError:
                    pass
            finally:
                os.unlink(temporary_path)
        key = path.read_text().strip()
    except OSError:
        raise ImproperlyConfigured(
            'Set SECRET_KEY or make the local .dev-secret readable and writable.'
        ) from None
    if not key:
        raise ImproperlyConfigured('Set SECRET_KEY or provide a nonempty local .dev-secret.')
    return key
