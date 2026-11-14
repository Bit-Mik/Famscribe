# Famscribe

Django creator platform with public and gated posts, digital downloads, verified email buyer access, paid messaging, fixed 30-day memberships, creator dashboards and payout operations. Posts use plain text. Membership renewals are separate purchases; there are no automatic charges or recurring mandates.

## Development

Use native Python 3.12 or newer and Node 24:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
npm ci --ignore-scripts
npm run build
.venv/bin/python manage.py migrate
.venv/bin/python manage.py createsuperuser
.venv/bin/python manage.py runserver 127.0.0.1:8080
```

The repaired workspace already has a native `.venv`; the supplied Windows `venv` is not usable on Linux. Development email goes to the local console until SMTP is configured. Sign-in links are single-use, expire in 15 minutes, and do not appear in API responses. Keep console output private. Signup requires email activation; existing creator login uses a password, with email password recovery. The four original demo accounts no longer accept the shared seed password; their sample profiles remain visible. Manage intended creator accounts through signup or admin.

```bash
.venv/bin/python manage.py test --settings=famscribe_project.settings_test --noinput
npm test
.venv/bin/python manage.py check
.venv/bin/python manage.py makemigrations --check --dry-run
.venv/bin/python scripts/rehearse_migrations.py
```

Tests use disposable uploads and a test database. Every outbound gateway request is blocked unless mocked. The CI workflow runs the suite on SQLite and PostgreSQL. `scripts/rehearse_migrations.py` copies the existing SQLite database, migrates the copy, and checks record counts, financial amounts/references and database integrity.

## Access and storage

Buyer identity comes from a consumed email verification token, never a submitted address or legacy email-only session. Chat polling checks the creator or verified buyer. Product downloads require capture-confirmed ownership; posts require an unexpired period for their specific tier, or ownership by the creator. Refunds and disputes suspend access. A won dispute restores access only for the original remaining period.

Uploads are stored in `private_media/`, with existing `media/` retained as a read-only legacy source. `/media/...` authorizes each file through its database owner and entitlement. KYC files are available only to their creator or authorized staff. Protected responses use private/no-store caching and attachment delivery where appropriate. Keep an R2 bucket private and disable public bucket URLs/custom domains. Do not configure Nginx/CDN/static servers to serve either upload directory directly. Public profile images and listing covers are authorized by the same application endpoint.

Validate new upload size, extension and image/PDF/archive/video signatures. Images are compressed to WebP; posts receive a watermark. Existing uploads are preserved instead of rewritten. Archive tiers/products to retain posts and purchases. Closing a creator account disables sign-in and public listing while retaining financial records and purchased files.

## Payment lifecycle

Paid checkout requires verified creator KYC and a verified buyer session. Orders contain no automatic Route transfers. Browser signatures are verified, and provider capture/order/amount/currency are checked. Access and earnings depend on captured payment state; fund transfers must also be reconciled before funds become withdrawable. Commission is a fixed 15% using integer paise. Archived purchased files remain downloadable. Any membership refund ends access for that purchase; renewal periods are recomputed from capture dates. Ending membership access ends all remaining periods for that tier without requesting a refund.

Both webhook URLs use the same signed, idempotent handler. Subscribe the payment account to `payment.captured`, `payment.failed`, `refund.processed`, `payment.refunded`, supported `payment.dispute.*`, `transfer.processed` and `transfer.reversed`; subscribe RazorpayX to `fund_account.validation.completed` and supported `payout.*` events. Set the correct webhook secrets separately. Send subscriptions to `/payments/webhook/razorpay/`; the previous accounts URL remains compatible. Capture/refund/transfer handling can read provider state and returns retryable errors if it cannot verify it.

Legacy positive transactions remain recorded but cannot grant access or withdrawals until their real provider payment is confirmed. Records with no valid gateway order require manual investigation; do not manufacture replacement payment IDs or mark records successful manually.

```bash
# Reads provider state and updates local records; never moves money.
.venv/bin/python manage.py reconcile_payments --limit 100
.venv/bin/python manage.py reconcile_payments --transaction-id 123
```

## KYC, bank verification and payouts

Creators submit identity documents for manual staff review in Django admin. Review real documents before setting KYC verified. This is an internal review workflow, not a fabricated hosted provider onboarding API or a substitute for the provider's required account approval. Saving a bank account resets verification. RazorpayX creates a vendor contact, fund account and validation request; signed validation results establish account verification. Provider identifiers and verification flags are read-only in admin.

Payouts stay disabled until `PAYOUTS_ENABLED=True` and the RazorpayX account, permissions and credentials are configured. Requests need verified KYC, a verified fund account, at least ₹500 and sufficient capture/reconciliation-confirmed earnings. Reservations are atomic and use unique request references. Refunds reduce the net balance; previously transferred funds and requested/processing/completed payouts are deducted. Payout destination and amount are immutable. Admin financial records are read-only.

```bash
# List requests; no provider calls or disbursement.
.venv/bin/python manage.py process_payouts
# Read known provider payout status only.
.venv/bin/python manage.py process_payouts --reconcile
# Explicitly disburse a specific reservation through RazorpayX.
.venv/bin/python manage.py process_payouts --execute --payout-id 123
# Remove expired auth records periodically.
.venv/bin/python manage.py prune_auth
```

A provider timeout retains the reservation as processing. Retry with the same provider idempotency key; never create a second request to replace an uncertain payment. Unresolved requests older than six days require provider investigation before retrying. Match provider amount/currency/destination/reference and reconcile reversals. Refunds or disputes after an already executed payout can create a creator debt; the available balance remains zero until later earnings cover it. Operator support must resolve such debts and disputed funds with the provider.

## Production deployment

Use PostgreSQL and an HTTPS reverse proxy. Production reads only process/container environment: set `APP_ENV=production`, a long random `SECRET_KEY`, explicit `ALLOWED_HOSTS`, HTTPS `PUBLIC_BASE_URL`, PostgreSQL credentials, real SMTP/from-address, and enabled provider credentials/webhook secrets. `.env.example` documents all variables. Do not reuse the local `.env` wholesale. Only enable `TRUST_PROXY=True` when the proxy strips and sets `X-Forwarded-Proto` itself. The proxy must support secure cookies and must not serve uploads as static files.

The Dockerfile builds pinned frontend assets and serves the Django application through Gunicorn and WhiteNoise as a nonroot user. Mount persistent private/legacy upload volumes and keep separate database/upload backups. After building, run `manage.py migrate --noinput` once as a release step, then start Gunicorn. Docker builds/deployment and hosted PostgreSQL were not executed during this local repair.

For a native deployment:

```bash
.venv/bin/python manage.py migrate --noinput
.venv/bin/python manage.py collectstatic --noinput
.venv/bin/python manage.py check --deploy
.venv/bin/gunicorn famscribe_project.wsgi:application --bind 127.0.0.1:8080 --workers 3 --timeout 90
```

Run these with the production environment. Provision SMTP, private storage, provider accounts and webhook endpoints, then complete sandbox checkout/refund/dispute/verification/payout acceptance checks before enabling live payments. Reconciliation commands require an operator/job runner; no scheduled jobs or live money movement were created as part of this repair.
