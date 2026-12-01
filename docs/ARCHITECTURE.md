# Code structure

Famscribe is a Django application organized into business domains. Keep related operations together and use explicit service calls between domains. Additional processes can handle future uploads and background jobs without changing the account or ledger model.

## Where code belongs

| Location | Responsibility |
| --- | --- |
| `apps/accounts/authentication/` | Shared account registration, eligibility policies, sessions, Google and Auth0 provider adapters |
| `apps/accounts/views/` | Authentication routes, creator settings/reviews, public discovery/offers, member library and view switching |
| `apps/accounts/services/email.py` | Legacy/recovery email proof and verified member sessions |
| `apps/accounts/services/profiles.py` | Creator settings, identity submissions and account closure |
| `apps/accounts/services/creator_setup.py` | Member-to-creator setup and transactional page-address assignment |
| `apps/accounts/services/banking.py` | Bank submission, staff review and gateway verification |
| `apps/accounts/page_addresses.py` | Reserved names and current database checks for public page addresses |
| `apps/payments/views.py` and `forms.py` | JSON checkout, confirmation and wallet funding with shared input validation |
| `apps/payments/checkout.py` | Item selection, renewal consent and ownership-bound payment confirmation |
| `apps/payments/wallet_views.py` | Server-rendered wallet and funding recovery pages |
| `apps/payments/webhooks.py` | Signed gateway callbacks and event handling |
| `apps/payments/services.py` | Payment state transitions, delivery and refund accounting |
| `apps/payments/presentation.py` | Checkout response fields shared with chat and wallet flows |
| `apps/payments/wallet*.py` | Prepaid ledger, funding, purchase and renewal operations |
| `apps/analytics/` | Earnings, payout requests/execution and reporting |
| `apps/content/`, `apps/products/`, `apps/chat/` | Publishing, entitlements, downloads and messaging |
| `famscribe_project/api_urls.py` and `apps/<domain>/api_urls.py` | Versioned JSON routing with routes owned by each domain |
| `apps/common/api.py` | Stable JSON errors for API endpoints |
| `apps/common/` | HTTP parsing, permission helpers, storage, health, cache, support, backup and test isolation |
| `famscribe_project/config/` | Environment loading, secret validation, database and storage configuration |
| `apps/<domain>/tests/` | Backend regression tests for that domain |
| `frontend/input.css` | Authored Tailwind styles |
| `frontend/tests/{unit,e2e,auth0}/` | Payment client tests, main browser journeys and isolated Auth0 journeys |
| `apps/common/static/common/js/core/` | Shared browser requests, local preferences, draft storage and submission state |
| `apps/common/static/common/js/ui/` | Shared status and recovery-link rendering |
| `apps/accounts/static/accounts/js/profile.js` | Creator-profile tabs, checkout and sign-in dialogs |
| `apps/<domain>/templates/` | Page markup and template components, with configuration passed in data attributes |
| `deploy/`, `scripts/`, `docs/` | Deployment configuration, local tooling and engineering/product documentation |

`apps.accounts.views` and `apps.accounts.services` expose explicit stable imports. Existing URL names continue to resolve to those functions. Prefer focused modules when adding a feature; these exports are compatibility boundaries, not another place to implement logic.

Former flat account modules such as `account_auth`, `auth_views`, `google_auth` and `auth0_auth` also forward their public imports to the packages. Retain these interfaces for older callers and running processes. Preserve import contracts when moving modules and restart Python servers. The local runner verifies sign-in rendering before reporting readiness.

## Request and browser state

Use a domain URL module to register JSON entry points under `/api/v1/`. Views authenticate the caller, parse input, and translate domain outcomes into HTTP responses. Services own checks that affect records, access and money. Use [the API contract](API.md) when adding routes or changing response fields.

Use `FamscribeApi` for JSON requests and CSRF headers. Server-rendered templates provide endpoint URLs and initial values through named data attributes. Browser state keeps presentation details such as drafts, request keys and whether a form is submitting. Pending payment confirmations keep the original order and its recovery link. Django sessions and PostgreSQL own identity, entitlements and balances.

## Environment profiles

The existing Django settings profiles select the runtime. Local project settings can read the ignored `.env`. The isolated demo and tests have their own data and provider settings. Production and Render staging read injected process variables. Use [the environment variable template](../.env.example) for the supported names and the [deployment runbook](../deploy/README.md) for staging values.

## Data and access rules

- A Django User can have a Creator profile and a verified member identity. Auth0/Google identifiers attach to the same User; new public accounts remain members until explicit creator setup.
- Store durable accounts, entitlement decisions and financial records in PostgreSQL. Money remains integer paise, with atomic state transitions and database constraints. Never use a cache as the authority for balance or purchase access.
- Redis caches disposable public discovery identifiers. Recheck current database visibility and fall back to database reads on cache failure. Production jobs will need a separate durable queue.
- The private file and budgeted R2 backends serve full files and byte ranges through the same Django entitlement checks. Explore and creator profiles load video data on Play.
- `apps/content/video_jobs.py` claims durable post-video jobs, runs FFmpeg, and publishes the processed video and poster together. The creator dashboard shows the queue status. The web process and worker share the database and private storage.
- Public authentication does not grant staff privileges. Admin remains reachable only by its direct protected URL. KYC and bank review are active account operations; the former empty KYC app is removed.
- HTTP views parse input, call services and choose a response. Services own write locks, validation and state changes. Templates and JavaScript should never make financial or entitlement decisions authoritative.
- Keep historical migrations immutable. Model formatting must not introduce schema changes. Use a new migration for an intentional schema change and rehearse it on a separate database.

## Formatting and checks

Python uses Ruff with 100-character lines, sorted imports and single quotes. JavaScript/CSS uses Prettier. Generated Tailwind CSS and bundled vendor code are excluded from authored-code formatting. Ruff excludes historical migrations and local/private state.

```bash
.venv/bin/python -m ruff check .
.venv/bin/python -m ruff format --check .
npm run format:check
LOAD_DOTENV=False .venv/bin/python manage.py test --settings=famscribe_project.settings_test --noinput
.venv/bin/python -m unittest discover -s scripts/tests
npm test
npm run test:e2e
FAMSCRIBE_E2E_AUTH0=1 npm run test:e2e
```

Use `ruff format .` and `npm run format` to apply formatting. CI runs these checks and both browser suites. Provider simulations belong only in the disposable test process. Do not weaken production authentication to make a test pass.
