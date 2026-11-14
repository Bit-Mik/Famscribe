# Famscribe repair report

Completed locally on 15 November 2026. This report maps the 30 findings from the project review to the implemented changes and verification. The code repairs are complete; live provider/email acceptance and a production deployment remain operational work.

## Result

- Verified email identity replaces arbitrary buyer-email sessions.
- Chat, gated posts, paid files and identity documents enforce access in the backend.
- Captured, reconciled payments govern access and withdrawal balances; artificial success is removed.
- Memberships explicitly grant 30 days, support renewal and expiry, and can be ended without another charge.
- Refunds, disputes, transfer accounting and provider payout status are reconciled.
- Atomic payout reservations and tier slots are protected under concurrent requests.
- Signup, password recovery, account closure and settings are connected to real backend flows.
- Native dependencies, local compiled frontend assets, production settings, Docker and CI are supplied.

## Audit mapping

| # | Original problem | Implemented repair | Verification |
|---|---|---|---|
| 1 | Chat email impersonation unlocked purchases | BuyerIdentity established only after single-use email token; email-only sessions ignored | Impersonation and purchase-access regressions |
| 2 | Anonymous chat polling | Participant checks before rendering or marking read | Anonymous, other-buyer and authorized polling tests |
| 3 | Paid chat manufactured earnings | Checkout order required; one message delivered only after capture | Paid-send/capture/idempotency tests |
| 4 | Forged accounts webhook verified KYC/banks | Both URLs share the signed, idempotent webhook; account activation never substitutes for identity review | Unsigned webhook and bank adapter tests |
| 5 | Direct media bypassed authorization | Private local/R2 storage with guarded application media routes; legacy files use the same policy | Paid/legacy/KYC media and private-root tests |
| 6 | Blurred HTML exposed private body/previews | Locked body/media/preview values removed before rendering | Paywall HTML and private URL regressions |
| 7 | Tier/product deletion destroyed paid access | Archive listings; protected tier/financial relations and read-only ledger admin | Archive, protected deletion and historical-download tests |
| 8 | Unverified creators requested payouts | Verified identity, provider-verified bank, enabled/configured payout service required; paid checkout also requires KYC | Checkout/payout eligibility tests |
| 9 | Concurrent payouts double-spent balance | Creator write lock encloses balance read and immutable reservation | Two concurrent requests reserve at most one withdrawal |
| 10 | Dummy keys bypassed signature checks | Fail-closed configuration and constant-time HMAC; no debug bypass | Invalid signature and debug-disabled dummy-key tests |
| 11 | Capture/refund/failure state was incomplete | Separate order/payment IDs; provider capture/amount/currency checks, signed lifecycle events and reconciliation command | Capture, failure, refund-first, partial refund, replay and dispute tests |
| 12 | Memberships granted permanent access | Explicit fixed 30-day periods; expiry, purchase renewal, access-ending action and refund/dispute guards | Expiry, renewal, cancellation, historical/delayed capture and refunded renewal tests |
| 13 | Payouts were placeholders and transfers double-counted | Platform-held funds, transfer reconciliation, atomic reservations, explicit RazorpayX execution and signed status matching | Transfer deduction, idempotent execution, timeout and post-reservation refund tests |
| 14 | Fake KYC/penny-drop flows | Functional manual document review plus contact/fund-account/validation adapter; immutable provider flags | Provider entity contract and stale bank-response tests |
| 15 | Email and deployment security unfinished | Delivery failures reported; no token URLs in API responses; explicit SMTP/env and HTTPS/PostgreSQL production settings | Email error tests and production deployment checks |
| 16 | Replayed tokens/open redirects/GET logout | Hashed single-use tokens, safe redirects, session rotation, shared throttling and POST logout | Token, redirect, session, throttle and method tests |
| 17 | Mixed-case email lost access | Normalize new and legacy buyer emails consistently | Mixed-case capture/auth tests and migration rehearsal |
| 18 | Noncreator dashboards crashed | Shared creator role guard | Ordinary-user 403 tests across dashboards |
| 19 | Duplicate tier edit crashed | Creator-bound validation and handled database conflicts | Duplicate edit returns form/JSON errors |
| 20 | Creator could not see own gated posts | Owner access in profile and media policies | Owner profile/media test |
| 21 | Signed video URLs rendered as images | Media type derives from stored filename, with correct WebM/MP4/QuickTime MIME | Media metadata regression |
| 22 | Upload checks/compression inconsistent | Shared bounded validation/signature checks and native WebP processing with correct byte sizes | Corrupt/oversized uploads, PDF checks and service image-path tests |
| 23 | Disabled chat still accepted requests | Backend flag guards plus creator messaging settings | Disabled route and free/paid messaging tests |
| 24 | Stale Bloom filter reported availability | Authoritative database query for every availability result | Create-after-check slug regression |
| 25 | Pricing and four-tier rules differed | Free or at least ₹49; Decimal conversion, database constraints and four unique active slots | Exact/free pricing and database/concurrent tier tests |
| 26 | Revenue/audience metrics misleading | Current distinct memberships; fixed-term labels, net confirmed earnings and grouped local-date charts | Distinct audience, net refund balance and zero-height tests |
| 27 | Unbounded feeds/chats and repeated queries | Pagination, bounded 50-message windows, older-history controls and annotated unread counts | Bounded history, page rendering and query-count tests |
| 28 | Visible account/payment flows incomplete | Email-activated signup, recovery, password-confirmed closure, renewal links and visible verification errors | Account/recovery/closure tests and payment-client failure tests |
| 29 | Tests expected insecure behavior | Replaced unsafe expectations; disposable database/uploads and blocked HTTP in test runner | Backend security/financial/concurrency suite and JS payment-client suite |
| 30 | Windows runtime/CDN/deployment/docs incomplete | Native Python/Pillow, pinned UTF-8 requirements, compiled local assets, CI, Docker and current documentation | Dependency, build, collectstatic, template/JS and deployment checks |

Additional repairs: closed accounts cannot reactivate through old signup tokens; existing bank edits reject stale verification responses; historical captures use original dates and deterministic period order; payout execution rechecks refunds since reservation; retries older than six days require investigation; demo seeding avoids a shared password and is blocked in production. A rehearsed data migration disabled the known shared password on the four exact matching demo accounts, retaining their public sample profiles and records; custom passwords were preserved.

## Verification and preservation

- **89 backend tests passed**, including simultaneous payout reservation, payment capture and tier creation.
- **9 JavaScript payment-client tests passed**: verified capture, pending/failure feedback, cancellation, in-modal retry, CSRF and invalid responses.
- All Django templates compiled; dashboard/account/library pages rendered with representative records; rendered inline JavaScript/event handlers passed Node syntax checks.
- `manage.py check`: no issues and no silenced checks.
- Production `check --deploy`: no issues with explicit HTTPS/hosts/PostgreSQL configuration.
- `makemigrations --check --dry-run`: no missing migrations.
- Native dependency check, frontend build and manifest/static collection passed. Npm install reported no known vulnerabilities in the pinned packages at installation time.
- Migrations were rehearsed on a SQLite backup before application. All 10 existing business/user tables retained their record counts; transaction references and financial amounts were unchanged; foreign keys and integrity checks passed. The subsequent demo-password migration also passed rehearsal across the 14 current business/user tables before application.
- The local database retained **5 creators, 6 transactions and 0 payouts**. Five positive historical transactions await provider confirmation; their records remain intact and unavailable for withdrawal/access until reconciled.
- Existing uploads were preserved. Backups are in `backups/famscribe-before-repairs-20261114-232821.tar.gz` and `backups/famscribe-before-migration-20261115.sqlite3`, excluded from Git/container builds. The source backup excludes environment secrets and media; it is not a complete upload backup.
- Browser inspection confirmed Explore, profile layout, membership-tab interaction and locked-post messaging in an isolated sample site. The preview process stopped before the remaining browser checks; automated render/JS checks passed. Browser troubleshooting/summary tools subsequently failed automatic approval review, so full visual/browser flow coverage is not claimed.

## Remaining operational steps

1. Configure real SMTP/from-address, production PostgreSQL/HTTPS and persistent private storage; arrange database/upload backups.
2. Activate the required Razorpay/RazorpayX products, credentials and signed webhook subscriptions; review actual KYC documents and complete provider account/bank approval.
3. Investigate/reconcile the five historical positive transactions against actual provider records. Entries without a valid provider order cannot be verified automatically.
4. Run provider sandbox acceptance for capture, refunds, disputes, bank verification and payout reversals; enable live payments/payouts only after those checks.
5. Deploy, run release migrations/static collection, and operate the documented reconciliation/payout/auth-cleanup commands. The CI workflow and Docker configuration were added; remote CI, Docker build and a live PostgreSQL deployment were not executed here.

No live payments, payouts, provider bank validations or emails to real users were initiated during repair verification. Backend tests explicitly prohibit unmocked gateway HTTP.
