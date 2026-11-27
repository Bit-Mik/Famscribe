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

## Repository hygiene — 18 November 2026

Ignore local environment variants, dependency/build output, tool caches, coverage and browser reports, logs, generated Graphify data and branding drafts. The tracked `.env.example`, authored static assets, active templates, tests, deployment configuration and historical migrations remain source files. Docker context exclusions also cover local credentials and generated review artifacts.

The four generated Tailwind/Cropper/HTMX assets are no longer tracked; `npm run build` recreates them from the committed frontend sources and dependency lockfile. The documented local setup, CI and Docker already build these assets; the local runner reports the build command if assets are missing.

Removed the unreferenced `ChatThread.unread_count_for_creator` and `unread_count_for_buyer` properties and the inbox's unused unread-count annotation. No route, template, test or admin references those properties or the annotation. The existing read-state updates and inbox ordering/pagination remain in use. Account compatibility exports are retained as documented interfaces.

Validation: all 251 Django tests on SQLite, 16 local-runner tests and 10 payment-client tests pass. Ruff, Python formatting, Prettier, the asset build, Django system checks, migration drift checks and diff whitespace checks pass. Ignore-rule probes cover 32 excluded paths and 12 retained source paths. The four generated files remain on disk, and the chat model syntax tree is unchanged except for the two removed properties. Browser, PostgreSQL and Docker staging suites were not rerun for this cleanup.
