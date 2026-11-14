# Famscribe project context

See `DOCUMENTATION.md` for current behavior, local setup and deployment, `REPAIR_PLAN.md` for repair stages and `REPAIR_REPORT.md` for the audit mapping.

Django 5.2, native Python/Pillow, compiled local Tailwind assets and JavaScript. SQLite is for local development; production requires PostgreSQL and HTTPS. Creator auth uses Django roles; buyer auth requires a single-use email token. Private uploads and legacy uploads pass through the same entitlement endpoint. Products/tiers are archived; creator accounts are closed without deleting financial records.

Memberships are fixed 30-day access, renewed through separate checkout. Gateway capture and transfer reconciliation govern earnings; there is no dummy-signature bypass or automatic checkout split transfer. Manual identity review and provider bank verification are separate. Payout execution is an explicit operational command using an idempotency key. Provider/SMTP acceptance remains external configuration work.

UI uses a zinc/neutral palette, light/dark themes, creator profile iframe previews and bounded chat polling. Form writes and financial operations use app services where relevant. Posts are plain text; media type is derived from stored filenames. Tests block outgoing HTTP and isolate database/uploads.
