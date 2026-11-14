# Project repair plan

## Execution stages

1. **Access boundaries (audit 1–7, 16–17, 20, 23):** verified buyer identities, single-use email links, participant checks, guarded media delivery, archive instead of delete, private paywall rendering.
2. **Money and memberships (audit 8–14, 25–26):** capture-verified transactions, signed webhooks, refund/dispute handling, atomic payout reservations, provider-backed payout processing, finite membership periods and explicit renewal/cancellation.
3. **Product correctness (audit 18–24, 27–28):** creator role guard, form constraints, validated uploads, consistent image processing, media metadata, authoritative slug queries, bounded/paginated lists, registration/password recovery/account closure.
4. **Operations (audit 15, 30):** native runtime, explicit email/provider configuration, production security settings, compiled static assets, CI and deployment instructions.
5. **Verification (audit 29):** replace insecure expectations; add authorization, gateway lifecycle, concurrency, storage, media and account-flow regressions; check migrations and rendered pages.

## Data and integration decisions

- Preserve financial records and existing uploads; archive listings and deactivate accounts instead of cascading deletion.
- Ignore old email-only sessions. Only a consumed email-verification token establishes buyer identity.
- Store private uploads outside the public static directory. Legacy uploads are read through the same authorization endpoint.
- Offer explicitly described 30-day memberships, renewed through a new checkout. Do not claim automatic recurring billing without provider mandates.
- Use one platform-held balance and explicit payouts; do not also distribute automatic checkout transfers.
- Historical payments require capture reconciliation before becoming withdrawable. Preserve their records and provide a reconciliation command.
- Real email delivery, provider verification and money movement require configured accounts. Implement and test the integration adapters; do not manufacture success or execute live transfers during development.

## Progress

- [x] Review and source/database backup.
- [x] Access boundaries.
- [x] Money and membership lifecycle.
- [x] Product correctness and user flows.
- [x] Runtime and deployment configuration.
- [x] Regression suite, migration rehearsal, local migration and final report.

## Operational handoff

Code repair and local verification are complete. See `REPAIR_REPORT.md` for the mapping of all 30 findings and the required provider/email/production acceptance steps. Full browser verification was interrupted after the profile/membership smoke checks; automated template and JavaScript checks passed.
