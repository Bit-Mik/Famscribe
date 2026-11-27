from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.accounts.models import BankAccount, BankReview
from apps.common.security import creator_write_lock
from apps.payments.gateway import GatewayUnavailable, RazorpayGateway


def save_bank_account(creator, data):
    with creator_write_lock(creator.pk):
        bank = BankAccount.objects.filter(creator=creator).first()
        fields = (
            'account_holder_name',
            'account_number',
            'ifsc_code',
            'bank_name',
            'branch_name',
            'account_type',
        )
        values = {field: data.get(field, getattr(bank, field, '')) for field in fields}
        for field in ('account_holder_name', 'bank_name', 'branch_name', 'ifsc_code'):
            if field in data:
                values[field] = values[field].strip().upper()
        if (
            bank
            and all(getattr(bank, field) == values[field] for field in fields)
            and bank.review_status != BankAccount.ReviewStatus.REJECTED
        ):
            return bank
        from apps.analytics.models import Payout

        if creator.payouts.filter(status=Payout.Status.PROCESSING).exists():
            raise ValidationError(
                'A payout is processing. Please wait before changing your bank details.'
            )
        bank = bank or BankAccount(creator=creator, revision=0)
        for field in fields:
            setattr(bank, field, values[field])
        bank.revision += 1
        bank.is_verified = False
        bank.contact_id = bank.fund_account_id = bank.validation_id = bank.verification_error = ''
        bank.review_status = BankAccount.ReviewStatus.PENDING
        bank.review_reason = ''
        bank.reviewed_at = bank.reviewed_by = None
        bank.save()
    return bank


def review_bank_account(bank_id, reviewer, decision, reason='', expected_revision=None):
    from django.core.exceptions import PermissionDenied

    if (
        not reviewer.is_active
        or not reviewer.is_staff
        or not reviewer.has_perm('accounts.review_bankaccount')
    ):
        raise PermissionDenied('Bank review permission is required.')
    if decision not in BankAccount.ReviewStatus.values:
        raise ValidationError('Choose a valid review decision.')
    reason = reason.strip()
    if len(reason) > 1000 or (decision == BankAccount.ReviewStatus.REJECTED and not reason):
        raise ValidationError('Explain why the bank details need changes (up to 1,000 characters).')
    bank = BankAccount.objects.get(pk=bank_id)
    if bank.creator.user_id == reviewer.pk:
        raise PermissionDenied('Someone else on the team must review your bank details.')
    with creator_write_lock(bank.creator_id):
        bank.refresh_from_db()
        if expected_revision is None or bank.revision != expected_revision:
            raise ValidationError(
                'These bank details changed while you were reviewing them. Reload and review the latest submission.'
            )
        from apps.analytics.models import Payout

        if bank.creator.payouts.filter(status=Payout.Status.PROCESSING).exists():
            raise ValidationError(
                'A payout is processing. Resolve its status before changing the bank review.'
            )
        if decision == BankAccount.ReviewStatus.APPROVED:
            from apps.accounts.forms import BankAccountForm

            form = BankAccountForm(
                {
                    field: getattr(bank, field)
                    for field in ('account_holder_name', 'account_number', 'ifsc_code')
                }
            )
            if not form.is_valid():
                raise ValidationError(
                    'These bank details are incomplete or invalid. Ask the creator to submit corrected details.'
                )
        bank.review_status, bank.review_reason = decision, reason
        bank.reviewed_at, bank.reviewed_by = timezone.now(), reviewer
        bank.save(
            update_fields=[
                'review_status',
                'review_reason',
                'reviewed_at',
                'reviewed_by',
                'updated_at',
            ]
        )
        BankReview.objects.create(
            bank_account=bank,
            revision=bank.revision,
            decision=decision,
            reason=reason,
            reviewer=reviewer,
        )
        return bank


def verify_bank_account_penny_drop(bank_account):
    # Keep the reviewed submission stable until the bounded provider operation finishes.
    with creator_write_lock(bank_account.creator_id):
        return _verify_bank_account_penny_drop_locked(bank_account)


def _verify_bank_account_penny_drop_locked(bank_account):
    bank_account.refresh_from_db()
    if (
        bank_account.review_status != BankAccount.ReviewStatus.APPROVED
        or not bank_account.reviewed_at
    ):
        raise ValidationError('Bank details must be approved before provider verification.')
    gateway = RazorpayGateway(payouts=True)
    fingerprint = {
        field: getattr(bank_account, field)
        for field in ('account_holder_name', 'account_number', 'ifsc_code', 'revision')
    }

    def save_current(**values):
        with creator_write_lock(bank_account.creator_id):
            changed = BankAccount.objects.filter(
                pk=bank_account.pk, review_status=BankAccount.ReviewStatus.APPROVED, **fingerprint
            ).update(**values)
            if not changed:
                raise GatewayUnavailable(
                    'Bank details changed during verification. Verify the current details again.'
                )
            for field, value in values.items():
                setattr(bank_account, field, value)

    try:
        contact = gateway.create_contact(
            bank_account.account_holder_name,
            bank_account.creator.user.email,
            str(bank_account.creator_id),
        )
        save_current(contact_id=contact['id'])
        account = gateway.create_fund_account(
            contact['id'],
            bank_account.account_holder_name,
            bank_account.account_number,
            bank_account.ifsc_code,
        )
        save_current(fund_account_id=account['id'])
        result = gateway.validate_fund_account(account['id'])
        save_current(validation_id=result['id'])
        apply_bank_verification(result)
        return result
    except (GatewayUnavailable, KeyError, TypeError):
        message = 'Provider verification is unavailable. Current details remain unverified; retry verification.'
        BankAccount.objects.filter(pk=bank_account.pk, **fingerprint).update(
            verification_error=message
        )
        raise GatewayUnavailable(message)


def apply_bank_verification(entity):
    validation_id = entity.get('id')
    fund = entity.get('fund_account', {})
    results = entity.get('results', {})
    if not isinstance(fund, dict) or not isinstance(results, dict):
        raise ValidationError('Invalid bank verification event.')
    fund_id = entity.get('fund_account_id') or fund.get('id')
    if not validation_id or not fund_id:
        return
    verified = entity.get('status') == 'completed' and results.get('account_status') == 'active'
    BankAccount.objects.filter(validation_id=validation_id, fund_account_id=fund_id).update(
        is_verified=verified,
        verification_error='' if verified else 'The provider could not verify this account.',
    )
