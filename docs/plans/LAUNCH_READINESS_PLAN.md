# Famscribe launch readiness plan

Prepared 19 November 2026. This is the current execution plan; the earlier product roadmap remains in [NEXT_PHASE_PLAN.md](NEXT_PHASE_PLAN.md).

## Current position

- The owner has purchased famscribe.in through GoDaddy. No public hosting has been selected or provisioned.
- The [website audit](../progress/WEBSITE_AUDIT.md) records repairs and passing local checks. Database migration and live banking acceptance remain unfinished.
- The application requires PostgreSQL in production. Local Docker staging, private storage support and database health checks exist, but the latest application/data still need a verified PostgreSQL rehearsal. Earlier progress notes contain different runtime states; establish fresh evidence before relying on them.
- The owner operates an unregistered business and cannot currently onboard to RazorpayX. Cashfree documents Individual onboarding, but activation of SecureID bank verification and any payout product for Famscribe remains unconfirmed. No replacement provider has been selected.
- Preserve existing accounts, purchases, memberships, bank reviews, wallets, uploads and all staged/unstaged work. Keep demo data and credentials separate from production.

## Problems and acceptance gaps to address first

The database rows below are investigation/acceptance gaps, not claims of newly reproduced bugs. The banking implementation gaps are confirmed by source inspection during this planning pass.

| ID  | Problem or gap                                                                                                                           | Required resolution                                                                                                                   |
| --- | ---------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------- |
| D1  | The specific remaining database failures and current runtime state are not yet documented together.                                      | Inventory the active databases, migrations and reported failures; reproduce and list findings before fixing them one by one.          |
| D2  | A complete migration of the intended existing data to PostgreSQL, with fresh regression and recovery evidence, has not been established. | Rehearse import, verify every original record and financial total, reset sequences, and boot an independent restored copy.            |
| B1  | Bank verification currently depends on a provider the owner cannot activate.                                                             | Confirm an eligible provider and its product access, or explicitly select a manual workflow. Determine payout eligibility separately. |
| B2  | The bank service reports accepted/pending validation responses as verification failures.                                                 | Represent pending, verified and failed results correctly; display the next action consistently.                                       |
| B3  | Repeated verification calls create new contacts, fund accounts and validation requests; uncertain requests lack reconciliation.          | Reuse known provider objects and reconcile pending/uncertain requests before any new paid check.                                      |
| B4  | Failed-validation webhooks are ignored, and the bank service has no provider status-fetch reconciliation.                                | Handle success and failure callbacks plus status recovery for the chosen provider.                                                    |
| B5  | The shared webhook accepts a checkout or RazorpayX signing secret for bank/payout events.                                                | Authenticate each event with the secret belonging to the appropriate product/provider.                                                |
| B6  | Staff approval and the provider check are separate manual operations; a completed automated run/status/retry workflow is missing.        | Finish the selected workflow using the existing admin and management-command patterns.                                                |
| B7  | Payout readiness requires RazorpayX verification and a RazorpayX fund-account identifier.                                                | If another verification method is selected, model its result accurately and preserve the separate payout requirements.                |
| L1  | Public hosting, real email delivery, domain callbacks, private cloud storage and production operating procedures need acceptance.        | Complete these on protected staging after the database foundation and banking decision are ready.                                     |

## Delivery order

| Batch | Work                                                       | Complete when                                                                                                                                                                     |
| ----- | ---------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1     | Database audit, repairs and PostgreSQL migration rehearsal | Findings are closed or explicitly explained; the latest backend tests pass on PostgreSQL; imported data and an independently restored application are verified.                   |
| 2     | Bank verification and payout workflow                      | An eligible method is selected; staff and creator states are accurate; retries, callbacks, changed details and payout safeguards pass meaningful tests.                           |
| 3     | Protected hosted staging                                   | The chosen host runs the tested image with PostgreSQL, HTTPS, persistent private uploads, backups and monitoring.                                                                 |
| 4     | Provider, email, access and policy acceptance              | Sign-in, email, uploads/downloads, payment recovery, refunds and the selected banking/payout workflow work in their intended environments; published terms match actual behavior. |
| 5     | Release and a small opt-in pilot                           | Launch checks pass, recovery is documented, famscribe.in/www DNS and HTTPS work, and the owner has selected the initial pilot participants.                                       |

Provider eligibility research and hosting availability checks can proceed during Batch 1. Application repairs and the data rehearsal do not depend on buying a server or receiving bank API credentials.

## First work session: database audit and rehearsal

1. Record the current code/configuration baseline and identify the intended source data. Check available PostgreSQL/Docker tooling and current migration state without starting a production cutover. Keep project, demo, browser-test and rehearsal databases distinct.
2. Use the existing SQLite backup mechanism and migration-rehearsal helper where applicable. Inventory private and legacy uploads and retain private backups outside Git. Do not print passwords, tokens, personal bank details or identity documents in reports.
3. List each reproducible database problem with its trigger, affected records, severity and proposed repair. Fix the root cause one issue at a time, adding regression coverage for data, money, concurrency or permission behavior.
4. Run the latest backend suite against an isolated PostgreSQL 16 database, matching the existing staging/CI configuration. Exercise concurrent wallet spending, payout reservation, capture/refund replay and changed bank submissions using disposable records and mocked providers.
5. Rehearse importing a source snapshot into a separate PostgreSQL database. Handle content types, permissions and sequences deliberately; preserve account IDs, password hashes, provider references, timestamps, money in integer paise and file keys. Do not combine imported users with seeded demo accounts.
6. Compare every original record/field and reconcile wallet, payment, membership and payout totals. Validate constraints and foreign keys. Restore a PostgreSQL backup into another isolated database, boot the application against it and verify readiness, existing account access and protected files.

Deliverable: a database findings/repair report, private backup and comparison evidence, a repeatable migration procedure, and a recovery procedure that accounts for writes after a future cutover. A blank PostgreSQL database passing tests is only part of this acceptance.

Use [SCALABLE_INFRASTRUCTURE_PLAN.md](SCALABLE_INFRASTRUCTURE_PLAN.md), [deploy/README.md](../../deploy/README.md), the existing backup helpers and CI database matrix as the starting points. Perform the real source-data cutover only after the rehearsal passes and the release procedure is concrete.

## Banking work after the database foundation

### Resolve product access

The owner needs a clear answer from Cashfree or another candidate about bank-verification API activation for an Individual/unregistered creator marketplace. Obtain the product-specific document requirements, fees/taxes, minimum commitments, charging rules for failed requests and permitted use. Confirm any automated payout product separately; payment-gateway activation alone does not establish either capability.

References: [Cashfree onboarding requirements](https://www.cashfree.com/docs/help/onboarding-related/onboarding-faqs), [bank verification FAQs](https://www.cashfree.com/docs/help/secure-id/bav) and [SecureID pricing](https://www.cashfree.com/docs/help/secure-id/general-faqs).

If manual verification is chosen, record ownership evidence, the reviewer, the submission revision and any independently confirmed small-transfer reference. Label the method as manual. Keep provider identifiers and payout eligibility truthful; staff approval must not manufacture a provider verification result.

### Finish the implementation for the selected method

- Reuse the current bank review service, revision checks, admin and commands. Add only the provider-specific integration required by the selected method.
- For automated checks, record queued/pending/success/failure/uncertain states and provider-returned ownership information. Keep slow provider work outside the admin save transaction; reuse the existing background-command pattern for processing and reconciliation.
- Reconcile accepted or uncertain requests before retrying. Preserve the identity of the reviewed bank submission so delayed responses cannot verify changed details.
- Handle terminal failure as well as success and verify the appropriate callback secret. Compare ownership/name results with the reviewed creator evidence and give staff a clear mismatch outcome.
- Verify mocked success, pending, failure, timeout, duplicate request/event, wrong signature, mismatched account/name, rejection and bank-detail changes. A manual review or third-party bank check must not silently enable an unavailable RazorpayX payout route.
- Document operator run/status/retry steps and the selected payout process. Use provider test environments where available; no live deposits, transfers or real bank verification are performed as part of code tests.

Current source areas: accounts bank service/model/admin/status, payments gateway/webhooks, analytics payout service and their existing tests. Keep checkout and bank verification credentials and enablement independent.

## Hosting and staging

Try Oracle Ampere A1 as the free staging candidate if capacity is available. Current Oracle Always Free documentation lists a total allowance equivalent to 2 OCPUs and 12 GB RAM; verify the account's Console limits before provisioning. Test the ARM image and dependency compatibility. A paid 2–4 GB VPS is the fallback after the owner chooses a budget; 4 GB gives more room for the app and PostgreSQL together. The 1 GB Oracle Micro instance would need a reduced worker count and measured memory use.

Oracle's free instances can be unavailable or reclaimed when idle. Keep recoverable backups independent of the VM. Hosting capacity is a recommendation to validate, not a load-test result.

For hosted staging:

- Use a protected staging.famscribe.in environment with its own database, credentials and uploads. Keep public launch separate from staging access.
- Deploy the existing Docker application with a measured worker count, PostgreSQL near the app, HTTPS, health checks and logs. Use Redis only for its existing disposable cache purpose if needed.
- Use private R2 or verified persistent private storage for uploads. Identity documents remain restricted to authorized operators. Preserve existing uploads during any storage migration and compare checksums.
- Replace the localhost-only Caddy certificate/network configuration with the chosen host's public HTTPS setup. Keep PostgreSQL and Redis off public ports.
- Verify automated database/upload backups, an independent restoration, resource monitoring and an application/schema-compatible rollback.

Reference: [Oracle Always Free resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm). No hosting account or DNS change is made by this plan.

## Final launch gates

1. Database and banking batches have evidence and no unresolved issue that could lose data, misstate balances, grant paid access incorrectly or misdirect a payout.
2. The hosted application uses production settings, explicit hosts, an HTTPS public base URL and private secrets. Current migrations and deployment/readiness checks pass.
3. Auth0/Google callbacks and logout origins use the final domain; real sign-in and email delivery are verified. Configure the email provider's domain records and check support contact details.
4. Test creator publishing, member purchases/renewals, protected downloads, payment recovery/refunds and staff review on desktop/mobile. Verify selected reconciliation and renewal jobs against the intended environment; enable only accepted features.
5. Terms, privacy, refund, creator payout/fee and community policies describe the actual workflow and legal operator. Agree a remedy for failed delivery or creator closure before taking payments.
6. Add famscribe.in and www.famscribe.in at the host, apply its DNS records in GoDaddy, verify HTTPS and the canonical-domain redirect, and update public URLs/webhook registrations. The registrar can remain GoDaddy.
7. Begin with an owner-selected opt-in pilot, observe actual onboarding/access/support, and monitor exceptions before expanding. Plan at least one full 30-day membership cycle before judging renewal behavior.

## Decisions still open

- Bank verification method and an eligible payout route for the owner's current business status.
- Hosting availability, budget and region. Oracle A1 is a candidate, not a selected or provisioned server.
- Which existing data belongs in production, actual database failure details, and the pilot participants.

## Keep outside this batch

Defer a new provider framework, Celery/queue infrastructure, new product pages, galleries, multi-GB resumable uploads, adaptive video, following, recommendations, mobile apps and growth features unless a reproduced launch issue requires one. The existing product/infrastructure plans retain those items.

This planning pass inspected current sources and earlier reports. It did not run a new application test suite, migrate an active database, change banking behavior, provision a server, change DNS or move money.
