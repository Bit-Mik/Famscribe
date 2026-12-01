"""Conservative accounting for the app's dedicated R2 Standard bucket."""

from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.common.models import R2BucketBudget, R2StoredObject

DB = 'r2_budget'
MAX_BYTES = 9_000_000_000
MAX_CLASS_A = 900_000
MAX_CLASS_B = 9_000_000


class R2BudgetExceeded(Exception):
    pass


def _locked_budget(bucket, *, preflight=False):
    budget, _ = (
        R2BucketBudget.objects.using(DB)
        .select_for_update()
        .get_or_create(pk=1, defaults={'bucket': bucket})
    )
    if budget.bucket != bucket:
        raise R2BudgetExceeded('Cloud storage is unavailable for this bucket.')
    if not preflight and not budget.verified_empty:
        raise R2BudgetExceeded('Cloud storage is temporarily unavailable.')
    return budget


def reserve_request(bucket, *, class_a, preflight=False, upload=None):
    # 32 UTC dates cover a full monthly billing cycle even when it starts mid-day.
    today = timezone.now().date()
    first_day = (today - timedelta(days=31)).isoformat()
    index = 0 if class_a else 1
    limits = getattr(settings, 'R2_BUDGET_LIMITS', {})
    limit = limits.get('class_a', MAX_CLASS_A) if class_a else limits.get('class_b', MAX_CLASS_B)
    # The separate connection keeps R2 reservations if a listing transaction rolls back.
    with transaction.atomic(using=DB, durable=True):
        budget = _locked_budget(bucket, preflight=preflight)
        days = {
            date: counts for date, counts in budget.operations_by_day.items() if date >= first_day
        }
        if sum(counts[index] for counts in days.values()) >= limit:
            raise R2BudgetExceeded('Cloud storage reached its request limit. Try again later.')
        fields = ['operations_by_day']
        if upload is not None:
            key, size = upload
            if budget.stored_bytes + size > limits.get('bytes', MAX_BYTES):
                raise R2BudgetExceeded('Uploads are paused because cloud storage is full.')
            if R2StoredObject.objects.using(DB).filter(pk=key).exists():
                raise R2BudgetExceeded('This upload could not be reserved. Try uploading it again.')
            R2StoredObject.objects.using(DB).create(key=key, size=size)
            budget.stored_bytes += size
            fields.append('stored_bytes')

        days.setdefault(today.isoformat(), [0, 0])[index] += 1
        budget.operations_by_day = days
        budget.save(using=DB, update_fields=fields)


def verify_empty_bucket(bucket, check_empty):
    with transaction.atomic(using=DB, durable=True):
        if _locked_budget(bucket, preflight=True).verified_empty:
            return
    check_empty()
    with transaction.atomic(using=DB, durable=True):
        budget = _locked_budget(bucket, preflight=True)
        budget.verified_empty = True
        budget.save(using=DB, update_fields=['verified_empty'])


def confirm_upload(key):
    R2StoredObject.objects.using(DB).filter(pk=key).update(confirmed=True)


def delete_confirmed_upload(bucket, key, delete):
    with transaction.atomic(using=DB, durable=True):
        budget = _locked_budget(bucket)
        obj = R2StoredObject.objects.using(DB).filter(pk=key).first()
        if obj is None:
            delete()
            return
        if not obj.confirmed:
            raise R2BudgetExceeded('Cloud storage could not confirm the upload.')
        delete()
        budget.stored_bytes -= obj.size
        budget.save(using=DB, update_fields=['stored_bytes'])
        obj.delete(using=DB)
