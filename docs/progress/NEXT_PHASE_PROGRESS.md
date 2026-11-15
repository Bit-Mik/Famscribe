# Next phase implementation progress

## Current acceptance — 15 November 2026

The codebase is reorganized into focused account authentication/views/services packages and app test packages. Payment webhooks and checkout response presentation are separated from checkout views. Shared HTTP parsing lives in common. Verified dead code is removed; active account creation, pending activation, KYC/bank review, wallets and delivery rules remain. See `docs/ARCHITECTURE.md` and `docs/progress/CODEBASE_CLEANUP.md`.

- All 205 backend tests pass on SQLite and PostgreSQL. The Docker runtime skips one Node syntax test because Node is a build-stage dependency; that test passes on the host.
- All 58 desktop/mobile browser cases pass: 54 existing journeys and 4 isolated Auth0 journeys. Ten payment-client tests and ten runner tests pass.
- Ruff lint/format and Prettier checks pass. Asset build, dependency consistency, migration drift and whitespace checks pass. CI includes formatting and both browser suites.
- The cleaned staging image is running with PostgreSQL 16, Redis 8 and HTTPS at `https://localhost:8443`; deployment and Redis read/write checks pass. Its CA is exported to `.local/staging/root.crt`.
- Database restoration into a scratch database matched 36 tables/217 rows. Two disposable upload probes matched after archive restoration using SHA-256. Task-owned scratch resources/probes were removed; private reports/snapshots are under `.local/staging/validation/`. A full independent recovery-stack boot and real source-data cutover remain separate.
- PostgreSQL regression exposed a 32-bit refund multiplication overflow. Casting before multiplication now retains exact integer paise and ceiling rounding. A large/partial-refund regression covers it. Threaded tests close their own persistent database connections cleanly.
- Auth0 code and schema migration are implemented; Google and email/password Universal Login preserve member-first accounts, original passwords, wallet history and admin boundaries. Requested MCP configuration is saved in Codex; tenant authorization/restart is still needed for management tools.
- The owner added all three website credentials to private `.env`; public tenant discovery and RS256 support passed. The owner confirmed restarting the cleaned preview at `http://127.0.0.1:8088` with Auth0 enabled after automatic restart review timed out twice. Automatic review also timed out for the read-only live site/provider check. Complete live Google/password login, callback acceptance and secret exchange remain unverified; isolated browser login checks passed.

Earlier sections below record previous implementation batches and their acceptance state. They do not supersede this update.

Updated 15 November 2026. Source direction: `NEXT_PHASE_PLAN.md`, plus the requested member wallet and operations/support work. The first Batch A slice and the follow-ups below are implemented locally; the entire development plan is not complete.

## Delivered locally

- Shareable post pages at `/creator/<page>/posts/<id>/` with canonical links and public-only descriptions. Full text and attachments use existing owner/exact-tier entitlement rules. Expired, future, revoked, refunded and disputed memberships cannot open protected content.
- Membership pages at `/creator/<page>/memberships/<id>/` with price, explicit fixed 30-day terms, creator benefits, paginated member archive, public samples, current/upcoming access and intentional renewal. Higher-priced memberships do not imply other tiers' content. Separately sold downloads are excluded.
- An optional 1,000-character public-preview field, separate from the paid body/media, in creator publishing and editing. Existing posts retain their content and start with an empty preview. No paid attachment is used as a public preview.
- Explore preserves its preview experience while adding direct post links. Profile post titles and membership titles now open their detail pages.
- Direct membership checkout carries a validated post reference. Both confirmed checkout and purchase-status recovery can return to the selected post. Dismissed checkout reuses its original order. Uncertain capture directs buyers to the existing purchase.
- Help, pricing/fee examples and footer navigation. The platform-fee example comes from the actual 15% calculation; other provider charges are not represented as included.
- Verified-email support requests at `/support/`, optionally linked to a purchase belonging to the same buyer. Private ticket pages show status/replies. Django admin provides the initial operator queue; request history and financial facts are read-only there. No outbound support messages or provider operations run.
- Shared member-first Google/email/password access and explicit creator setup are documented separately in `AUTH_SETUP.md`.

## Existing behavior made explicit

Membership archive access lasts only while the relevant confirmed period is active. If a creator closes their public page, current members can still open retained posts through direct member links until expiry; new buyers cannot join. Closed creators' public posts are hidden. Deleting a post still removes that post; a purchase reference is retained for support. Refunds require review. Optional prepaid-wallet renewals are now implemented as described below.

The current checkout and help copy describe these rules. Final refund/non-delivery policy, gateway-charge responsibility, receipt issuer, content policy and operator staffing still require owner decisions before paid launch.

## Verification

- 191 Django backend tests pass, including direct Gmail/Workspace account reuse, password confirmation for third-party Google addresses, retained buyer history protection, public-cache suspension/fallback behavior, shared sign-in, member-first accounts, explicit creator setup/account reuse, hidden and protected admin access, existing payment/bank/wallet boundaries and private support history.
- 54 desktop/mobile browser tests pass across direct Google linking without extra email, shared sign-in, member-first landing, Member-to-Explore switching, removed profile email label, creator setup, hidden admin navigation, existing creator/member flows, wallet spending/recovery, cancellation, two-way support and operator review feedback.
- 10 payment-client tests and 9 local-runner tests pass. Asset build, dependency consistency, Django checks and migration drift checks pass.
- All four new migrations were rehearsed on separate copies of both project and demo SQLite databases. Existing account, content, product, transaction, membership, payout and chat rows were compared using every original column and remained identical. Integrity/foreign-key checks passed. Private pre-migration backups are in `.local/offer-migration-check/`.
- Migrations are applied to the project and isolated demo. The managed sample-data site runs at `http://127.0.0.1:8088` with real payments and Google credentials disabled. Browser payment/Google fixtures exist only in the disposable test server.
- Google web-client and real mail-provider acceptance are not complete. The last recorded remote CI and Docker/PostgreSQL/HTTPS staging limitations remain; this batch makes no new external acceptance claim.

## Next implementation steps

1. Bring member Home/Library, grouped membership/download access and member Inbox forward from Batch B alongside creator drafts/autosave. Follow `MEMBER_EXPERIENCE_PLAN.md` for consumer pages, identity linking, delivery order and acceptance criteria. Creator/member navigation is implemented; recent-content feeds, grouping, member Inbox and dedicated account settings remain planned.
2. Settle and implement the paid-launch policy decisions, operator ownership/reporting path and provider-charge presentation. Extend the support queue with assignment and decision history; the current queue is an initial local workflow.
3. Finish the rest of Batch A: stronger creator membership pitch, featured public work, optional publishing expectations, sharing controls and privacy-preserving visit-to-confirmed-join attribution. Do not count free joins or owner previews as paid conversion. Introduce scheduling only after background work has reliable retries and visibility.
4. Complete the independent launch track: configure/accept Google and SMTP, run remote CI, exercise actual PostgreSQL/HTTPS staging and restoration, reconcile authorized provider sandbox cases and historical unconfirmed purchases. No live payment/payout execution is authorized by this progress note.

No invitations, external messages, production scheduled jobs, real payments or payouts were performed. The managed local preview now runs the sample-wallet renewal worker. Work remains local and unpushed.

## Dashboard feedback follow-up — 15 November 2026

All six reported dashboard issues are addressed: the identity dropdown arrow has an explicit right inset; bank buttons open an accessible popup; submissions wait for operator approval; rejection messages and review history appear on the payouts page; messaging/closure inputs follow the active theme; Messaging matches the other settings cards; and header breadcrumbs follow the current page.

The bank review service and Django admin require a separate authorized operator, record decisions against a submission revision and block stale approvals and changes during processing payouts. Manual approval cannot bypass identity/provider checks or payout configuration. Provider checks remain an explicit operational command; no real provider call was made.

The new review migration was rehearsed on separate project/demo copies, preserving every original row and column with valid integrity/foreign keys. A synthetic previously provider-verified bank retained its provider data and became pending manual review. Private backups/evidence are in `.local/bank-review-migration-check/`. The migration is applied to both databases; all original project/demo rows were compared again and preserved. The demo creator's requested email remains `biswaji0010@gmail.com`. The managed local preview runs at `http://127.0.0.1:8088`.

## Creator/member switching — 15 November 2026

The shared hamburger menu now offers Creator/Member selection to people with creator access. Member view opens the existing purchase library, with memberships, downloads, payment history and support navigation. Pure members receive the consumer menu and optional Start creating. Switching uses proven account identity, preserves creator privileges and membership rules, refuses email-based staff/inactive/closed/ambiguous escalation and preserves authentication age for sensitive closure. Shared sign-out clears both contexts. No schema change is required.

`MEMBER_EXPERIENCE_PLAN.md` defines the next member build: returning-member Home/Library, grouped access, content reader, Inbox, member settings and durable identity linking, then reliable receipts/notifications and follows/saves. The broader plan now prioritises this member work alongside creator publishing. All 162 backend and 44 browser tests pass; assets build and migration drift checks pass. Existing demo data is preserved and the managed preview is restarted on port 8088.

## Prepaid wallet, operations and conversations — 15 November 2026

Implemented the owner's chosen site-only prepaid wallet model at `/wallet/`, with a balance ledger, funding request recovery, wallet payment options for memberships/downloads/messages and optional consent-based 30-day renewals. Insufficient funds, suspension, frozen wallets and higher prices stop renewal. Cash withdrawal/member transfers are unavailable. Local credit is sample only and cannot fund payouts; normal live settings keep wallet funding disabled. Funding capture/refund/dispute tests use mocked providers.

The staff operations home now exposes review queues. Identity decisions and suspend/restore actions require reasons and audit records; stale document decisions and self-review are blocked. Bank manual/provider gates remain distinct. Wallet balances and provider facts are read-only; audited wallet freezing and confirmed wallet-purchase refunds have explicit operator controls. A separate restricted local `demo-operations` account was created; its private password file is `.local/demo/operations-credentials.json`. Creator credentials and the requested email are retained.

Support now has private member/team conversations and follow-ups, retaining both earlier replies and subsequent messages. A follow-up reopens resolved cases. Creators can use their signed-in managed email to ask for help without a separate creator support account. Replies are in-app; real email delivery remains outstanding.

Three additive migrations were rehearsed on separate project/demo copies with every original row/column preserved and valid integrity/foreign keys, then applied to both. No existing wallet credit, renewal consent or account action was manufactured. Evidence/backups: `.local/wallet-operations-migration-check/`. The actual preview was smoke-tested with creator login and the restricted operator login; wallet/support/settings/KYC and review queues passed, and user administration was denied to the operator.

Current validation: **180 backend, 50 desktop/mobile browser, 10 payment-client and 7 runner tests pass**; assets, Django checks, migration drift and whitespace checks pass. Browser screenshots were inspected. See `WALLET_OPERATIONS.md` for commands, funding reconciliation and unactivated production timer templates. PostgreSQL concurrency, provider/SMTP acceptance, remote CI, staging, policies and the remaining member Home/Library/Inbox work are still separate next steps.

## Shared account sign-in and private admin navigation — 15 November 2026

The main site now offers one Sign in entry. Email links, Google and existing passwords default to Member view; an explicitly requested safe destination is retained. New proven email/Google accounts are normal users with no creator or staff privileges. Start creating collects name, public page address, work description and publishing confirmation before adding a Creator to the same account. Existing memberships, purchases, wallet credit and demo credentials are retained. Previously issued pending creator activation links remain compatible. Public creator handles and chat labels use the chosen page address/display name rather than internal member usernames.

Admin workspace links are removed from every website menu, including staff menus. Operators open `/admin/` directly and authenticate using the protected staff login; ordinary members/creators cannot open its queues, and existing review permissions still apply. No admin role can be obtained through the public account flow.

Verification: **185 backend tests pass**. The full **52 desktop/mobile browser tests passed**, then **40 affected account, publishing, chat and Explore cases passed again** after updating public handles. Shared sign-in/menu screenshots were inspected on desktop and mobile. Asset build, Django checks, migration drift and whitespace checks pass. No schema change was introduced. The managed preview was restarted at `http://127.0.0.1:8088`; checks using existing demo credentials confirmed member-first creator login, explicit switching, no website admin links, direct restricted operator access and denial of user administration. The smoke check changed no wallet, creator setup or support data. Google/SMTP remain disabled or local-only in the demo; production acceptance and remaining member product work are still outstanding.

## Google priority, Explore switching and scalable infrastructure — 15 November 2026

Google and existing passwords are the main sign-in choices; email links remain a collapsed fallback. Authoritative verified Gmail/Workspace tokens connect one eligible existing account immediately without Famscribe mail. Third-party Google addresses require existing account proof before claiming old records; a password can link them without email. Stable subjects remain attached to their original account, and staff/closed/inactive/ambiguous matches remain blocked. Local Google can be explicitly enabled with `--google-config .env`, importing only OAuth keys; actual credentials and Google provider acceptance are still pending at the user's request to prepare code/instructions first.

The Member hamburger toggle redirects to Explore. Creator profile no longer displays the “Viewing as…” email label. Wallets, purchases, existing demo credentials and admin protections are retained.

Redis backend configuration, JSON serialization, a 60-second public suggestion-ID cache, current-visibility checks and failure fallback are implemented. Redis/connection checks were added to the separate PostgreSQL Docker staging stack and CI configuration. No private access rules, wallet balance, financial locks or sessions move to Redis. `SCALABLE_INFRASTRUCTURE_PLAN.md` recommends private R2 downloads/images and signed Stream video, and describes direct resumable uploads, quarantine/processing, protected retrieval and a rehearsed PostgreSQL cutover. The current bounded upload/proxy implementation remains until that next media pipeline is built.

Docker install was attempted with the owner's authorization; sudo requires their local administrator password. The install/start instructions are pending with the owner. Docker/PostgreSQL/Redis runtime validation and migration of existing SQLite data could not be performed in this environment. Redis's Python client was installed; cache semantics are tested locally using isolated cache/mocks. Do not claim a PostgreSQL data cutover or live Redis acceptance yet.

Validation: **191 backend, 54 desktop/mobile browser, 10 payment-client and 9 runner tests pass**, plus build, dependency, Django/migration and whitespace checks. Sign-in screenshots were inspected. Managed preview restarted on 8088 and checked with the existing creator/restricted operator: Member redirects to Explore, profile email label is absent, direct admin stays protected. Private smoke evidence is `.local/google-cache-check/preview_check.py`. No real Google login, mail delivery, cloud provisioning, purchase/provider operation or external push was performed.
