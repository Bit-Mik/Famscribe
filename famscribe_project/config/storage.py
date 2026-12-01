import os
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured

R2_ENVIRONMENT = {
    'AWS_ACCESS_KEY_ID': 'access_key',
    'AWS_SECRET_ACCESS_KEY': 'secret_key',
    'AWS_STORAGE_BUCKET_NAME': 'bucket_name',
    'AWS_S3_ENDPOINT_URL': 'endpoint_url',
}


def r2_options():
    from botocore.config import Config

    values = {key: os.environ.get(key, '') for key in R2_ENVIRONMENT}
    missing = [key for key, value in values.items() if not value.strip()]
    if missing:
        raise ImproperlyConfigured(f'Configure R2 settings: {", ".join(missing)}.')
    try:
        endpoint = urlsplit(values['AWS_S3_ENDPOINT_URL'])
        if endpoint.scheme != 'https' or not endpoint.hostname:
            raise ValueError
    except ValueError:
        raise ImproperlyConfigured('AWS_S3_ENDPOINT_URL must be an HTTPS endpoint.') from None
    return {
        **{option: values[key] for key, option in R2_ENVIRONMENT.items()},
        'region_name': 'auto',
        'max_memory_size': 2 * 1024 * 1024,
        'querystring_auth': True,
        'querystring_expire': 3600,
        # R2 does not support every optional checksum sent by the AWS SDK.
        'client_config': Config(
            signature_version='s3v4',
            retries={'total_max_attempts': 1, 'mode': 'standard'},
            connect_timeout=5,
            read_timeout=15,
            s3={'addressing_style': 'path'},
            request_checksum_calculation='when_required',
            response_checksum_validation='when_required',
        ),
    }


def storage_settings(*, production, cloud_storage):
    default = {'BACKEND': 'apps.common.storage.PrivateFileSystemStorage'}
    if cloud_storage:
        default = {
            'BACKEND': 'apps.common.storage.BudgetedR2Storage',
            'OPTIONS': r2_options(),
        }
    static_backend = (
        'whitenoise.storage.CompressedManifestStaticFilesStorage'
        if production
        else 'apps.common.storage.DevelopmentStaticFilesStorage'
    )
    return {'default': default, 'staticfiles': {'BACKEND': static_backend}}
