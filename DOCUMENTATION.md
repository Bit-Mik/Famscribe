# Famscribe

Django creator platform with public and gated posts, digital downloads, verified email buyer access, paid messaging, fixed 30-day memberships, creator dashboards and payout operations. Posts use plain text. Memberships can be renewed manually or through explicitly authorised prepaid-wallet deductions. Card/UPI checkout does not create a recurring mandate. Live wallets are disabled by default; the local demo uses sample credit.

## Development

Use native Python 3.12 or newer and Node 24:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
cp .env.example .env
npm ci --ignore-scripts
npm run build
.venv/bin/python scripts/dev.py start --port 8088 --exact-port
```

Open http://127.0.0.1:8088. The managed runner defaults to isolated demo data; it does not load `.env`, deliver email, contact payment providers or alter the working database/uploads. Each demo gets a unique creator password in `.local/demo/credentials.json` (private permissions). Buyer activation, signup and recovery emails are saved in `.local/demo/emails/`; open the sign-in link from the latest file. Fixtures are created once, and later restarts preserve your demo edits. Paid checkout and payouts are disabled in this preview.

To enable Auth0 in the isolated preview, configure its three private keys and callback/connection settings, then restart with `--auth0-config .env`. See [authentication setup](docs/setup/AUTHENTICATION.md). The runner imports only Auth0 keys; all other demo isolation remains in place. See [code structure](docs/ARCHITECTURE.md) for module ownership, formatting and test commands.

```bash
.venv/bin/python scripts/dev.py status
.venv/bin/python scripts/dev.py logs
.venv/bin/python scripts/dev.py stop
```

Without `--exact-port`, the runner tries the requested port and the next 19 ports, then prints the selected URL. A custom empty `--data-dir` creates a separate demo. Existing unmarked directories and symlinked demo data are refused. The runner uses Linux process ownership checks and file locks; use the manual Django command on other operating systems. Template edits appear on refresh; Python code changes require a restart.

To use the working project database, prepare and review its environment/migrations explicitly:

```bash
.venv/bin/python manage.py migrate
.venv/bin/python manage.py createsuperuser
.venv/bin/python scripts/dev.py start --mode project --port 8080
```

Project mode checks schema readiness and refuses production settings; it never seeds or automatically migrates project data.

The repaired workspace already has a native `.venv`; the supplied Windows `venv` is not usable on Linux. Development email goes to the local console until SMTP is configured. Sign-in links are single-use, expire in 15 minutes, and do not appear in API responses. Keep console output private. One public sign-in supports email links, optional Google and existing passwords. New email/Google accounts are members; a creator page is added only through Start creating after submitting a name, page address, description and publishing confirmation. The four original demo accounts no longer accept the shared seed password; their sample profiles remain visible.

```bash
.venv/bin/python manage.py test --settings=famscribe_project.settings_test --noinput
npm test
.venv/bin/python -m unittest discover -s scripts/tests
.venv/bin/python manage.py check
.venv/bin/python manage.py makemigrations --check --dry-run
.venv/bin/python scripts/rehearse_migrations.py
```

Tests use disposable uploads and a test database. Every outbound gateway request is blocked unless mocked. The CI workflow runs the suite on SQLite and PostgreSQL. `scripts/rehearse_migrations.py` copies the existing SQLite database, migrates the copy, and checks record counts, financial amounts/references and database integrity.

Browser regression tests start their own disposable demo on port 8091 and use a fake provider inside that test process only. The browser blocks external resources and substitutes the checkout script. Normal demo/project servers never install that adapter.

```bash
npx playwright install chromium
npm run test:e2e
```

On Linux, Playwright may request additional system libraries (`npx playwright install --with-deps chromium`). CI installs these on Ubuntu. This workspace's browser binaries are under `/tmp/famscribe-playwright`; use `PLAYWRIGHT_BROWSERS_PATH=/tmp/famscribe-playwright npm run test:e2e` here. The GitHub workflow also contains a Docker staging build/smoke job. Remote runs remain unverified until repository access and a push are completed.

## Backup and local recovery

Use a quiet maintenance window: stop application writers while snapshotting database and uploads so they represent one logical point in time. SQLite is copied through its backup API, never by copying an open database file. Both private and legacy upload directories are included. Archives contain a checksum/size manifest and use private permissions; store an encrypted copy off this disk as part of operational backup policy.

```bash
APP_ENV=development LOAD_DOTENV=False DATABASE_URL= DB_ENGINE= USE_CLOUD_STORAGE=False \
  .venv/bin/python manage.py backup_local --output backups/famscribe-new-snapshot.tar.gz
.venv/bin/python manage.py restore_local --archive backups/famscribe-new-snapshot.tar.gz --destination .local/new-recovery
```

Output filenames and restore directories must be new. Recovery rejects traversal, links, duplicate members, corrupt checksums and invalid SQLite data. It never restores over the project database/uploads. The command intentionally refuses PostgreSQL and cloud storage; use the procedures in `deploy/README.md` and provider-native backups there. Local backup data includes private account/financial information and must not be committed or shared as an ordinary source artifact.

## Access and storage

Buyer identity comes from a consumed email verification token, never a submitted address or legacy email-only session. Chat polling checks the creator or verified buyer. Product downloads require capture-confirmed ownership; posts require an unexpired period for their specific tier, or ownership by the creator. Refunds and disputes suspend access. A won dispute restores access only for the original remaining period.

Uploads are stored in `private_media/`, with existing `media/` retained as a read-only legacy source. `/media/...` authorizes each file through its database owner and entitlement. KYC files are available only to their creator or authorized staff. Protected responses use private/no-store caching and attachment delivery where appropriate. Keep an R2 bucket private and disable public bucket URLs/custom domains. Do not configure Nginx/CDN/static servers to serve either upload directory directly. Public profile images and listing covers are authorized by the same application endpoint.

Validate new upload size, extension and image/PDF/archive/video/audio signatures. Product creation and editing support drag-and-drop with field-level browser checks before saving; server checks remain authoritative. Digital product originals are preserved, including PNG, SVG, PDF, ZIP, MP4 and WAV. The product file limit is 100 MiB. Displayed images such as avatars, banners, listing covers, previews and post images are compressed to WebP. Post images receive a watermark. New post videos (MP4, WebM or MOV, up to 50 MiB) are encoded before storage as H.264 MP4, up to 1280 pixels on the long edge and 30 frames per second. The app uses the result when it is smaller and keeps the original if it has embedded subtitles, artwork or alternate video tracks. Both WebP and video encoding can reduce fine detail. SVG product files are parsed without entity/DTD expansion and delivered as protected attachments. Headers are format checks, not full media decoding or malware scanning. Existing uploads are preserved instead of rewritten. Archive tiers/products to retain posts and purchases. Closing a creator account disables sign-in and public listing while retaining financial records and purchased files.

The minimum paid price is ₹10 in development and ₹49 when `APP_ENV=production`; 0 remains free. `MIN_PAID_PRICE_PAISE` supplies the form, checkout and browser rules. Migration `products.0006` lowers the database floor to ₹10 without changing listing data, while production validation and checkout retain ₹49. Apply migrations before restarting an existing preview; production regression tests retain the ₹49 rule and separately exercise development pricing.

## Payment lifecycle

Paid checkout requires verified creator KYC and a signed-in buyer; buyers do not need KYC or bank details. Orders contain no automatic Route transfers. Browser signatures are verified, and provider capture/order/amount/currency are checked. Standard gateway capture works without Route activation; Route accounts must enable `RAZORPAY_ROUTE_ENABLED` to reconcile transfers. Recorded transfer deductions remain intact when Route is disabled. Test purchases unlock test access but never become payout earnings. Commission is a fixed 15% using integer paise. Archived purchased files remain downloadable. Any membership refund ends access for that purchase; renewal periods are recomputed from capture dates. Ending membership access ends all remaining periods for that tier without requesting a refund.

See [Razorpay setup](docs/setup/RAZORPAY.md) for the opt-in local test checkout, capture settings, webhook registration and acceptance checks.

Both webhook URLs use the same signed, idempotent handler. Subscribe the payment account to `payment.captured`, `payment.failed`, `refund.processed`, `payment.refunded`, supported `payment.dispute.*`, `transfer.processed` and `transfer.reversed`; subscribe RazorpayX to `fund_account.validation.completed` and supported `payout.*` events. Set the correct webhook secrets separately. Send subscriptions to `/payments/webhook/razorpay/`; the previous accounts URL remains compatible. Capture/refund/transfer handling can read provider state and returns retryable errors if it cannot verify it.

Legacy positive transactions remain recorded but cannot grant access or withdrawals until their real provider payment is confirmed. Records with no valid gateway order require manual investigation; do not manufacture replacement payment IDs or mark records successful manually.

Buyer purchase history links to a private status page for each reference. It distinguishes unconfirmed captures, confirmed purchases, refunds and disputes, and displays membership access dates/states. “Check payment status” is an authenticated, CSRF-protected, rate-limited read of the existing provider order; it never creates an order or moves money. A missed browser callback can recover access after provider capture. Uncertain checkout/chat responses link directly to that purchase. Shared sign-in establishes member access through the proven account email; missing or ambiguous legacy emails require email proof. Purchase entitlements remain necessary to open paid work.

Creator dashboards now include a setup checklist derived from saved profile, listing, identity and bank states. Free publishing remains available before identity/bank approval. Identity approval gates paid checkout; bank verification is needed for withdrawals. Manual review and provider failures remain separate states.

```bash
# Reads provider state and updates local records; never moves money.
.venv/bin/python manage.py reconcile_payments --limit 100
.venv/bin/python manage.py reconcile_payments --transaction-id 123
```

## Creator and member views

The public site has one **Sign in** entry. Email, Google and existing password sign-in default to **Member** and open **My library** unless a safe destination was explicitly requested. A new proven email/Google account creates a normal User, with no Creator or staff privileges. **Start creating** requires extra publishing details and adds a Creator to the same account, preserving wallet credit and purchases. KYC and bank approval remain separate requirements before accepting payments/withdrawals.

The shared hamburger menu offers **Creator / Member** buttons when the signed-in person has creator access. Switching to Member opens **Explore** immediately. **My library** remains in the menu, with memberships, purchased downloads, payment history and help. A pure member sees consumer navigation and optional **Start creating**, without publishing or payout controls. Public browsing preserves the selected view; explicit creator/library pages show their own navigation. Public handles use the chosen creator page address, not internal account identifiers.

The switch is a CSRF-protected POST and changes navigation, not role permissions or purchases. An authenticated creator can establish member access through their unique managed email; ambiguous/missing emails require verified member sign-in. A verified member may explicitly open one eligible existing creator account for the same email. Email-only switching cannot open staff, inactive, closed or ambiguous creator accounts and never creates another creator profile. Existing separately proven identities are not silently merged. Switching does not refresh the authentication age required to close a passwordless creator account. Shared sign-out clears both current sign-in contexts.

**Admin workspace is absent from all website navigation**, including staff menus. Operators access `/admin/` directly and authenticate through the staff-only admin login. Public sign-in cannot authenticate staff accounts as administrators; existing granular review permissions still apply.

The next member product work is recorded in `docs/plans/MEMBER_EXPERIENCE_PLAN.md`: member Home/Library, grouped memberships/downloads, Inbox and account settings, followed by reliable notifications/receipts and saves/follows. New verified accounts now use one User for membership and creator setup; legacy ambiguous identities still require review.

## KYC, bank verification and payouts

Creators submit identity documents for manual staff review in Django admin. Review real documents before setting KYC verified. This is an internal review workflow, not a substitute for the provider's required account approval.

On the payouts page, **Add Bank Account**, **Update Bank Details** and **Bank Settings** open a popup. Submitting new or changed details saves them as **Pending review** without contacting a payment provider. Changed details clear approval and provider verification; an unchanged submission preserves its existing approval, while resubmitting rejected details starts a new pending revision. Bank changes and review decisions are blocked while a payout is processing.

Operators review details at `/admin/accounts/bankaccount/`. A reviewer must be active staff with the **Can approve or reject submitted bank details** permission (`accounts.review_bankaccount`); creators cannot review their own bank details, including staff creators. Choose **Approved** or **Changes needed**, enter a message to the creator and save. Rejection requires a message, displayed on the creator's payouts page alongside previous review messages. Review history records the operator, submission revision, decision, message and time. A stale review form cannot approve changed details. Review saves never call a provider or execute a payout. Existing staff access is used; the browser-test operator exists only in the disposable test database.

Manual bank approval and the provider bank check are separate gates. After approval, the operator-controlled `verify_bank_accounts` command can ask RazorpayX to create a vendor contact, fund account and validation request; signed validation results establish account verification. Provider identifiers and verification flags are read-only in admin. The command is read-only unless `--execute` is supplied. Migration `accounts.0012_bank_account_review` keeps existing account/provider data but requires a first manual review for every existing bank account.

```bash
# Inspect a saved account's review/check state without contacting a provider.
.venv/bin/python manage.py verify_bank_accounts --bank-id 123
# Only after manual approval and authorized provider setup: initiate the bank check.
.venv/bin/python manage.py verify_bank_accounts --bank-id 123 --execute
```

Payouts stay disabled until `PAYOUTS_ENABLED=True` and the RazorpayX account, permissions and credentials are configured. Requests and execution both need verified KYC, manually approved bank details and a verified fund account; requests also need at least ₹500 and sufficient capture/reconciliation-confirmed earnings. Reservations are atomic and use unique request references. Refunds reduce the net balance; previously transferred funds and requested/processing/completed payouts are deducted. Payout destination and amount are immutable. Admin financial records are read-only.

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

The Dockerfile builds pinned frontend assets, includes FFmpeg for video compression, and serves the Django application through Gunicorn and WhiteNoise as a nonroot user. Native deployments need `ffmpeg` (with libx264 and AAC) and `ffprobe` on PATH. `/health/live/` reports process liveness and `/health/ready/` checks database connectivity and shipped migrations, returning 503 if unavailable. Probes expose no diagnostics and bypass HTTPS redirects for internal container checks; other production routes require HTTPS. Application errors are logged as JSON without request bodies or local variables.

`compose.staging.yml` prepares local PostgreSQL staging with separate secrets, private upload volumes, Caddy local HTTPS at https://localhost:8443, and Mailpit at http://127.0.0.1:8025. Generate its credentials with `.venv/bin/python scripts/prepare_staging.py`; then follow `deploy/README.md`. Docker is absent in this workspace, so builds/staging smoke checks and PostgreSQL restoration have not run locally. SMTP to real recipients and real provider sandbox acceptance remain separate requirements.

For a native deployment:

```bash
.venv/bin/python manage.py migrate --noinput
.venv/bin/python manage.py collectstatic --noinput
.venv/bin/python manage.py check --deploy
.venv/bin/gunicorn famscribe_project.wsgi:application --bind 127.0.0.1:8080 --workers 3 --timeout 90
```

Run these with the production environment. Provision SMTP, private storage, provider accounts and webhook endpoints, then complete sandbox checkout/refund/dispute/verification/payout acceptance checks before enabling live payments. Reconciliation commands require an operator/job runner; no scheduled jobs or live money movement were created as part of this repair.

### Neon PostgreSQL

Set the hosted Django process’s `DATABASE_URL` to the pooled TLS URL for `famscribe_app`. This role can read and write app data, use sequences, and read migration history. It cannot create schema objects or write migration history. Preserve the TLS and channel-binding query options. `DATABASE_URL` takes precedence over the individual `DB_*` settings.

Keep the direct owner URL (`DATABASE_URL_UNPOOLED` locally) in the release job’s secrets. For `manage.py migrate`, set the release process’s `DATABASE_URL` to that direct owner URL. The same owner applies future migrations so grants on new tables and sequences are inherited. Keep the runtime URL in the web service’s secrets. Check `/health/ready/` and the homepage after each release.

The local `.env` holds both URLs. Use `neon deploy --no-env-pull` for future policy applies so the CLI preserves the restricted runtime URL. The isolated demo and regression settings use their own databases.

Neon currently retains six hours of recovery history for this project. A point-in-time restore on a disposable branch recovered a deleted test row and preserved all 60 Django migrations. During a recovery, restore to an isolated branch first and verify app readiness and record counts before switching traffic. Recovery beyond the configured window requires a separate backup.

### Cloudflare R2

Set these in the hosted app’s environment when configuring the private bucket.

```dotenv
USE_CLOUD_STORAGE=True
AWS_STORAGE_BUCKET_NAME=famscribe-private
AWS_S3_ENDPOINT_URL=https://ACCOUNT_ID.r2.cloudflarestorage.com
AWS_ACCESS_KEY_ID=
AWS_SECRET_ACCESS_KEY=
```

Create a new private **Standard** bucket with public access disabled and no transitions to Infrequent Access. Use a bucket-scoped R2 Object Read & Write token. `AWS_S3_ENDPOINT_URL` is the R2 account’s S3 endpoint.

Apply the Django migrations using the direct Neon owner connection. Then, with R2 enabled and the web process’s normal database settings, run:

```bash
.venv/bin/python manage.py init_r2_budget
```

This checks that the bucket has no objects or unfinished uploads before enabling media requests. Django serves files through `/media/` and keeps the existing access checks. Test with a disposable upload and an unauthorized download before opening the app to users.

FamScribe caps this bucket at **9 GB of stored data**, **900,000 Class A requests**, and **9 million Class B requests** over a rolling 32-day window. All workers use the same PostgreSQL budget and debit it before sending a request. Requests that exceed the budget return HTTP 503. Successful deletes free space. An upload whose outcome is uncertain keeps its reservation until an operator verifies the outcome.

Cloudflare’s free allowance is account-wide. Use this bucket exclusively through FamScribe. Other buckets, dashboard tools, and direct credentials can use the shared allowance outside the app’s limits. Keep R2 disabled after restoring Neon to an earlier point until the database budget and bucket contents have been reconciled. The initialization command preserves existing accounting.

## Creator access and next phase updates (15 November 2026)

Shared member-first sign-in supports email links and optional Google sign-in, alongside existing passwords. Creator setup uses plain page-address wording and requires explicit publishing details; new sign-in does not create a creator page. Password recovery retains the live checklist. Read `docs/setup/AUTHENTICATION.md` for provider setup and account/linking safeguards.

Google is the primary passwordless option; email links are a collapsed fallback. Verified Gmail/Workspace users sign in and connect a unique eligible existing account directly, with no Famscribe email. Third-party Google email addresses need existing-account proof before claiming previous records; password confirmation can provide it without email. Local Google needs OAuth credentials and the explicit `--google-config .env` runner option. The creator-profile “Viewing as…” label is removed.

The first slice from `docs/plans/NEXT_PHASE_PLAN.md` adds direct post/membership pages, separate public previews, checkout return-to-post handling and private purchase-linked support. Read `docs/progress/NEXT_PHASE_PROGRESS.md` for implemented behavior, validation and remaining launch decisions. The local demo remains at http://127.0.0.1:8088.

Prepaid wallet payments, optional 30-day renewals, identity/account review actions, wallet review/refunds and private support conversations are now implemented. See `docs/setup/WALLET_OPERATIONS.md` for local admin access, renewal processing, provider reconciliation and live activation requirements.

PostgreSQL is already required in production and configured in Docker staging. Redis is now configured via `REDIS_URL`, with a 60-second public creator-suggestion cache and database fallback; Redis contains no private content, wallet balance or access permissions. Run `manage.py check_cache` to verify a configured Redis connection. See `docs/plans/SCALABLE_INFRASTRUCTURE_PLAN.md` for the PostgreSQL cutover and proposed large-file/private video architecture. The current upload/proxy limits have not been raised or replaced by that future pipeline.
