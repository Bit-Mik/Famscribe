import os

from django.core.exceptions import ImproperlyConfigured


def postgres_url_settings(url):
    from psycopg2 import ProgrammingError
    from psycopg2.extensions import parse_dsn

    try:
        if not url.startswith(('postgresql://', 'postgres://')):
            raise ValueError
        connection = parse_dsn(url)
        if not all(connection.get(key) for key in ('dbname', 'user', 'host')):
            raise ValueError
    except (ProgrammingError, ValueError):
        raise ImproperlyConfigured('DATABASE_URL must be a PostgreSQL connection URL.') from None
    connection.setdefault('sslmode', 'require')
    if connection['sslmode'] not in ('require', 'verify-ca', 'verify-full'):
        raise ImproperlyConfigured('DATABASE_URL must require TLS (sslmode=require or stronger).')
    connection.setdefault('connect_timeout', '5')
    return {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': connection.pop('dbname'),
        'USER': connection.pop('user'),
        'PASSWORD': connection.pop('password', ''),
        'HOST': connection.pop('host'),
        'PORT': connection.pop('port', ''),
        'CONN_MAX_AGE': 60,
        'CONN_HEALTH_CHECKS': True,
        'DISABLE_SERVER_SIDE_CURSORS': True,  # Compatible with Neon's transaction pooler.
        'OPTIONS': connection,
    }


def database_settings(base_dir, *, production, cloud_storage):
    url = os.environ.get('DATABASE_URL', '').strip()
    if url:
        default = postgres_url_settings(url)
    elif os.environ.get('DB_ENGINE') == 'postgresql':
        required = ('DB_NAME', 'DB_USER', 'DB_PASSWORD')
        missing = [key for key in required if key not in os.environ]
        if missing:
            raise ImproperlyConfigured(f'Configure PostgreSQL settings: {", ".join(missing)}.')
        default = {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': os.environ['DB_NAME'],
            'USER': os.environ['DB_USER'],
            'PASSWORD': os.environ['DB_PASSWORD'],
            'HOST': os.environ.get('DB_HOST', 'localhost'),
            'PORT': os.environ.get('DB_PORT', '5432'),
            'CONN_MAX_AGE': 60,
            'CONN_HEALTH_CHECKS': True,
            'OPTIONS': {'connect_timeout': 5},
        }
    else:
        if production:
            raise ImproperlyConfigured('Use PostgreSQL in production.')
        if cloud_storage:
            raise ImproperlyConfigured(
                'Cloud storage budgets require a shared PostgreSQL database.'
            )
        default = {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': os.environ.get('SQLITE_PATH', base_dir / 'db.sqlite3'),
            'OPTIONS': {'timeout': 30},
        }
    databases = {'default': default}
    if cloud_storage:
        databases['r2_budget'] = {**default, 'TEST': {'MIRROR': 'default'}}
    return databases
