# Phase 2: Famscribe paid beta

Prepared 15 November 2026.

## Intended outcome

A small group of creators can onboard, publish a product or membership, receive a confirmed purchase, deliver the promised access, and request a reconciled payout. Supporters can understand their purchase status, recover access and renew a membership. Operators can diagnose failed payments and resolve support requests.

The repair report records 89 passing backend tests and 9 passing payment-client tests. Full browser coverage, remote CI, a Docker deployment and real provider acceptance have not been completed. Treat those as the starting point for this phase, not as verified production readiness.

Planning assumptions: keep Django, server-rendered templates, local Tailwind assets, Razorpay/RazorpayX, and fixed 30-day memberships. Use PostgreSQL in staging/production. Begin with a proposed pilot of 3–5 creators and 10–20 supporters; confirm the cohort before sending invitations.

## Delivery order

| Milestone | Priority | Deliverables | Acceptance gate |
|---|---|---|---|
| 1. Repeatable development and staging | P0 | Reliable local start/stop commands, isolated demo fixtures, functioning Git/CI, staging deployment, private storage and error visibility | A clean checkout can start locally; CI runs on SQLite and PostgreSQL; staging passes a smoke check and a backup restoration exercise |
| 2. Verified commerce operations | P0 | SMTP delivery, provider sandbox integration, webhook acceptance, legacy transaction review and controlled reconciliation jobs | Signup email arrives; checkout/capture/refund/dispute/bank/payout flows match provider records; uncertain requests never create duplicate charges or payouts |
| 3. Creator onboarding | P1 | Guided setup checklist, clear KYC/bank progress, first-listing flow and public-page preview | A new creator can activate an account and publish a free listing without assistance; paid publishing clearly explains verification requirements |
| 4. Supporter purchase experience | P1 | Purchase-status screen, useful library, membership renewal guidance, receipts and payment recovery | Buyers can see pending/confirmed/refunded purchases, recover access after a missed callback and understand exactly when membership access ends |
| 5. Operator support and browser quality | P0/P1 | Support queue, audited operational actions, complete browser tests, responsive/accessibility fixes | Operators can diagnose a purchase without editing ledger fields; critical flows pass on mobile and desktop using keyboard navigation |
| 6. Controlled beta release | P0 | Published purchase/support policies, release checklist, pilot measurement and rollback procedure | All launch gates pass; the pilot completes the creator-to-buyer-to-payout journey and unresolved money/access incidents have an owner |

Milestones 1 and 2 establish the launch dependencies. Creator/supporter interface work can proceed while external provider accounts are being approved. Complete the acceptance gates before inviting paying users.

## 1. Repeatable development and staging

- Add one documented local command and one stop command, with port selection, startup checks and useful logs. Keep sample data isolated from the working database. The previous server launch was blocked by execution approval review; a running instance has not been confirmed.
- Establish a usable Git repository and remote for this checkout. The managed `.git` placeholder was inaccessible during repair, and the added CI workflow has not run remotely.
- Build the Docker image and deploy a staging environment with PostgreSQL, HTTPS, private upload storage and working static manifests. Keep staging credentials and data separate from production.
- Add a health endpoint suitable for deployment checks, structured error reporting, and a release procedure for migrations.
- Back up the database and uploads, then restore them into an isolated environment. The repair snapshots do not include a full media backup.

Primary areas: `famscribe_project/`, `Dockerfile`, `.github/workflows/tests.yml`, `scripts/`, deployment documentation.

## 2. Verified commerce operations

- Configure a real email sender and test signup activation, buyer sign-in and password recovery in staging. Use authorized test recipients.
- Configure provider sandbox accounts and webhook secrets. Verify product/account permissions and webhook delivery rather than relying on mocked adapter tests.
- Exercise successful capture, authorization pending, browser callback loss, duplicate/out-of-order events, partial/full refunds, disputes, transfer reversals, bank-detail changes and payout timeout/reversal cases.
- Investigate the five unconfirmed positive historical transactions. Match each to actual provider records or record why it cannot be confirmed; preserve the original financial history.
- Run payment reconciliation and expired-auth cleanup through a controlled job runner. Add overlap protection, bounded batches, per-record failures and operator-visible last-run results. Plan payout execution separately with explicit operator control.
- Add operational alerts for failed webhook processing, long-pending captures and unresolved payout confirmations. Keep secrets and uploaded ID data out of logs.

Acceptance evidence: provider references matched to local records, duplicate-event tests, verified balance calculations and a documented recovery runbook. Production disbursement is a separate release decision.

Primary areas: `apps/payments/`, `apps/analytics/`, `apps/accounts/`, job/deployment configuration.

## 3. Creator onboarding

- Add a dashboard checklist: verify email → complete profile → submit identity → verify bank → publish first listing → preview/share page.
- Show KYC and bank states clearly: missing details, submitted, approved/rejected, provider error and next action. Include actionable rejection feedback.
- Make creating/editing/archiving/re-enabling listings consistent. Show free or paid pricing, membership duration and validation errors in the form where they occur.
- Add a first-post flow with a clear public-versus-membership visibility choice and preview. Preserve an archived membership gate when editing old posts.
- Explain which steps are required to accept payments and which are required to withdraw earnings.

Acceptance: complete onboarding with fresh creator accounts, both with and without provider approval; verify every displayed status against backend state.

Primary areas: account/dashboard views and templates, product/content forms and services.

## 4. Supporter purchase experience

- Add an authenticated purchase-status endpoint and screen keyed to the buyer's transaction reference. Display pending capture, confirmed access, failure, refund and dispute states.
- Resume an existing pending order where supported; guide a buyer to check the original purchase before starting another checkout after an uncertain result.
- Improve the library with distinct purchased items, search/filtering and clear active/upcoming/expired/ended membership states.
- Add confirmation receipts and optional expiry reminders through a transactional outbox with idempotent delivery. Keep marketing preferences separate from essential purchase emails.
- Explain the 30-day term, separate renewal purchase, access-ending action and refund policy before checkout.
- Define membership access when a creator closes an account. Keep purchased downloads accessible and implement a documented remaining-access or refund path for active members.
- Polish chat delivery feedback, saved drafts, unread indicators and older-history navigation. Test gateway dismissal, session expiry and slow verification without losing a draft.

Acceptance: a buyer can recover a purchase after closing checkout or losing a session, and receipts/reminders cannot be sent twice for the same event.

Primary areas: payment status/services, buyer library and profile templates, chat frontend, email/outbox models and jobs.

## 5. Operator support and browser quality

- Provide an operator queue for unconfirmed payments, payout exceptions, KYC decisions and buyer support. Link relevant records using internal/provider references.
- Record who performed a review or operational action, when, and why. Keep financial amounts, destinations and provider-derived statuses immutable through ordinary admin editing.
- Define support/refund permissions and integrate any provider action with idempotency and reconciliation. Resolve creator debt after a refund or dispute following payout through a documented process.
- Add browser tests for creator signup/recovery, profile editing, listing creation, free/paid purchase, gated content, chat, membership renewal/end-access and payout eligibility. Use mocked provider UI in CI and separate sandbox acceptance.
- Check mobile layouts, keyboard focus, modal dismissal, form labels, loading states, empty states and readable error feedback. Verify video playback/seeking and private media behavior using representative uploads.
- Add authenticated object-access checks to every new endpoint and preserve the existing regression suite.

Acceptance: browser tests and PostgreSQL tests pass in CI, no protected body/media is present in locked responses, and operators can investigate incidents without fabricating ledger state.

## 6. Beta launch and measurement

Before inviting paying users, require:

- Production environment, SMTP, storage, backup restoration and provider sandbox acceptance completed.
- Existing regression suite plus new browser/integration tests green; no unresolved critical access or financial defects.
- Membership, refund, support and uploaded-ID retention policies reflected accurately in the interface.
- Reconciliation jobs operating, exceptions visible, and a person assigned to review payout requests and support incidents.
- Release rollback tested with a database-compatible procedure; live payment/payout enablement explicitly controlled.

Track onboarding completion, first listing, first confirmed sale, checkout confirmation failures, time to resolve payment issues, supporter return/renewal, and payout turnaround. Set numeric targets after observing the pilot baseline.

## Later roadmap

After the beta establishes reliable purchase and payout behavior, prioritize recurring subscription mandates, creator discovery/search, coupons/bundles, richer post editing and media delivery improvements based on usage. Automatic subscriptions require provider mandates, renewal failures, cancellation and entitlement rules to be implemented together.

## First implementation batch

1. Reliable local launch/stop and isolated development fixtures.
2. Working Git/CI and a PostgreSQL staging deployment.
3. Full browser regression harness for existing critical flows.
4. SMTP and payment-provider sandbox acceptance.
5. Buyer purchase-status/recovery screen, followed by creator onboarding.

## Implementation progress — 15 November 2026

The first batch is in progress. The isolated Linux demo runner, health/readiness checks, full local SQLite/upload backup and verified restore, pinned Playwright harness, buyer purchase status/recheck screen, and creator setup checklist are implemented. The reported clipped unlock button is fixed and checked at the reported viewport and on mobile. See `PHASE_2_PROGRESS.md` for verification evidence and the next acceptance gates.

The configured remote is `https://github.com/Bit-Mik/Famscribe.git`. The GitHub connector still cannot access it; the user is granting repository access. Local Docker staging is prepared as requested, but Docker is absent on this machine. Remote CI, an actual Docker/PostgreSQL staging deployment, real SMTP/provider acceptance, legacy financial reconciliation, operator jobs/support, and the beta release remain outstanding. No live provider setup, scheduled jobs, invitations or money movement have been performed.
