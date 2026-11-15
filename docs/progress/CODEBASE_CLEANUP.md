# Codebase cleanup — 15 November 2026

The cleanup separates account authentication, views and services by responsibility, isolates payment webhooks and presentation, moves shared HTTP parsing out of payments, groups backend/frontend tests, and adds Ruff/Prettier checks. Plans, progress records and setup instructions are grouped under `docs/`; `README.md` points to the current guides.

Removed code was checked for runtime, command, template and test references before removal:

- Unused Bloom filter class, singleton and registration helper. Page-address validation remains database-backed, with reserved-name rules intact.
- Unused single-use email verification wrapper; active token consumption and recovery routes remain.
- Retired CreatorSignupForm and registration service. Member-first signup is the active path. Legacy pending-user activation is still covered by a fixture representing an existing pending account.
- Payment-success signal with no sender or receiver. The active demo renewal startup hook remains.
- Empty KYC app scaffolding. It contained no models or numbered migrations; account identity-review forms, routes and staff operations remain.
- Unreferenced mock-KYC forwarding module and obsolete login template. Historical webhook URLs still share the signed idempotent handler.
- Old standalone dummy-seeding script. The supported isolated `scripts/dev.py`/`seed_demo` flow remains and preserves existing demo edits.
- Unused account-home helper and uncalled image/listing creation wrappers. Active save operations retain file validation, watermarking and listing behavior; their existing tests use those operations directly.
- Unused imports, duplicate imports, unused assignments and misleading skeleton/signal comments.

All original model class definitions were compared as Python syntax trees against the private pre-cleanup source snapshot and remained identical. The existing numbered migrations were excluded from formatting and are unchanged by this cleanup. Accounts, uploads, wallet history, purchase records, provider settings and database contents were not deleted. Source snapshots excluding credentials are retained privately in `.local/refactor-backup/`.

Validation results are recorded in `NEXT_PHASE_PROGRESS.md` after final regression checks. Live provider login and content-storage work have separate acceptance steps; formatting and module moves do not establish those integrations.

## Sign-in compatibility repair

The already-running development server retained its original view functions in memory. Its next sign-in request attempted the moved `apps.accounts.account_auth` import and returned HTTP 500. The server was restarted with Auth0 enabled, and thin compatibility modules now preserve the old authentication, creator setup, offer, page-address and identity-review import paths. They forward to the focused implementations and are retained interfaces. The retired Bloom implementation, signup form and unused signal remain removed.

The local runner checks sign-in rendering alongside database readiness. Regression coverage recreates the old lazy import, checks compatibility contracts and rejects database-ready/page-broken startup. All 96 account and 12 runner tests pass. The live sign-in page returns HTTP 200 with Google, Auth0 and existing-password options. Existing accounts and records are preserved.
