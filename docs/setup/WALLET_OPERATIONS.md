# Wallet, reviews and support

The local preview is http://127.0.0.1:8088. Wallet is at `/wallet/`, operations at `/admin/`, and private help requests at `/support/`.

Operations has no link in the website navigation, even for staff. Open `/admin/` directly; only authorized staff can access its review actions. The public sign-in is member-first and does not authenticate staff accounts for administration.

## Member wallet

Members and creators use the same verified member identity and prepaid balance. Credit buys Famscribe memberships, downloads and paid message delivery. It cannot be withdrawn or transferred to another member. Funding requests accept ₹10–₹2,000 each; this is a per-request limit, not a total-balance limit. Membership messages remain free while the matching active membership grants free messaging.

Local wallets contain **sample credit only**. Add sample funds on the Wallet page and choose Famscribe wallet at profile checkout, membership checkout or in a paid conversation. No payment provider is contacted for these demo operations, and sample purchases never become withdrawable creator earnings. Existing creator credentials and the email biswaji0010@gmail.com are preserved. The configured preview uses Auth0 sign-in; checkout reuses the signed-in account without sending another email.

Membership checkout has auto-renew selected by default, with visible 30-day renewal terms and an option to turn it off before purchase. Consent and the agreed price are recorded with the purchase; renewal starts only after successful payment capture. Paid memberships renew from prepaid wallet credit, including when the initial purchase used card/UPI. Free memberships renew without a deduction. Existing purchases are not automatically enrolled: members can enable renewal from their membership details after confirming its price.

Each successful renewal purchases one new 30-day period. My library shows renewal status and links to Wallet to turn it off. Turning it off preserves current access; ending membership access or refunding it disables future renewal. Insufficient balance, frozen wallet, unavailable creator/tier, or a price exceeding consent stops renewal. A delayed or repeated payment callback cannot override a newer cancellation. There are no catch-up charges after downtime and no automatic card/UPI mandate. Buyers do not need identity verification or bank details; paid sellers and payouts retain their separate review requirements.

Each balance change has a unique ledger entry. Repeating a funding/purchase/refund request does not credit, debit or deliver twice. Live credit requires a matching captured provider payment, amount, currency and order. Funding refunds and disputes adjust credit and hold purchases backed by affected funds. Spending before a chargeback can leave a negative balance; this prevents spending replacement credit that was never funded. A verified dispute win restores eligible purchases, while wallet unfreezing still needs an operator decision. Purchase refunds return to the same wallet and revoke the refunded purchase's access.

## Operations

`seed_demo_operations --settings=famscribe_project.settings_demo` creates a separate local **demo-operations** staff account. Its random password is in `.local/demo/operations-credentials.json` (private file permissions). The command refuses production settings, preserves existing managed credentials, and does not promote the creator account. This account can review creators and banks, handle support, inspect payments/wallet records, freeze/unfreeze wallets, refund wallet purchases and archive listings. It cannot edit users or grant itself permissions. Production operator accounts must be provisioned separately.

The admin home links to identity, bank and support queues, suspended creators, wallets and purchases. Identity rejection needs a creator-visible explanation; stale document reviews are rejected. Bank approval and the separate provider bank check are both required for payouts. Operators cannot review their own creator identity or bank details. Suspend/restore actions require a reason and retain an audit record. Suspension prevents new purchases, renewals, publishing and payouts, while existing valid purchases retain direct access. A processing payout must be resolved before changing suspension state; closed accounts cannot be resumed through suspension controls.

Balances, provider identifiers and payment facts are read-only. Freezing/unfreezing a wallet requires an audited reason. Select up to 25 confirmed wallet purchases in Purchases and choose **Refund selected wallet purchases**, then provide a reason and confirm. This credits the original wallet and ends access. Gateway refunds require the provider's refund workflow; this action does not issue them.

Support accepts general questions or a reference belonging to the signed-in buyer. Members and creators can read their private conversation and add follow-ups. Operators use **Send a new reply** and set the case status. Earlier messages are retained; a member follow-up reopens a resolved case. Replies are visible on the request page. No outbound support email or promised response deadline has been configured.

## Live setup and scheduled renewals

Normal settings default `WALLET_ENABLED=False`; demo settings enable sample credit. Keep live wallet funding disabled until payment-provider acceptance, prepaid-credit/refund terms, staffed review/support, PostgreSQL concurrency checks and existing launch requirements are completed. `WALLET_ENABLED=True` then exposes live funding using the configured payment keys and signed existing webhook endpoint. It does not itself configure provider credentials, SMTP, HTTPS or a scheduler.

Useful bounded commands, run with the intended environment:

```bash
python manage.py process_wallet_renewals                    # inspect due subscriptions
python manage.py process_wallet_renewals --execute --limit 100
python manage.py reconcile_wallet_funding                  # inspect local funding records
python manage.py reconcile_wallet_funding --recheck --topup-id 123
```

The renewal command first recovers captured checkout consent that has not yet been activated, then processes due renewals. Its read-only mode lists both without changes. It only processes wallets matching the selected demo/live environment and never calls a provider. Funding recheck reads the provider and reconciles local credit/access; it cannot resolve a dispute as won without the signed dispute workflow. Commands do not initiate funding refunds or payouts. Ordinary `reconcile_payments` skips wallet purchases because their source funding must be reconciled instead.

The managed local demo processes opted-in **sample** renewals every 60 seconds. The worker exists only when demo mode and the managed development-instance marker are both set. Production timer templates are in `deploy/wallet-renewals.service` and `.timer`, with a five-minute cadence. They are **not installed or activated**. Adjust `/srv/famscribe`, service user and protected `deploy/wallet.env` to the actual deployment. That environment must select the intended production settings/database and wallet feature flag. Review due subscriptions before activation; monitor exit status and stderr. Do not run multiple environments against one wallet database.

## Migration and verification

New migrations: accounts `0013_creator_reviews`, common `0003_supportmessage`, payments `0008_wallet`. They add review fields, conversation/audit tables, wallet/ledger/funding/subscription/source-allocation records, and the payment source field. Existing transactions retain gateway source. No credit, consent, suspension or support-message history is manufactured for existing users.

They were rehearsed on separate copies of both databases before application, comparing every original row and column and checking SQLite integrity/foreign keys. Private backups and the comparison report are in `.local/wallet-operations-migration-check/`. Both project and demo databases have been migrated. No production database or real provider was changed.

Backend verification covers idempotency, insufficient funds, current price, atomic delivery rollback, cumulative refunds, multiple funding sources, disputes/restoration, renewal consent/stop rules, ownership/CSRF, staff permissions, stale identity review, suspension/payout guards and private support history. Browser checks cover desktop/mobile funding, message/download/membership spending, lost HTTP response recovery, renewal cancellation, operator feedback and two-way support. The backend suite passes on SQLite and PostgreSQL. Concurrent load testing and real payment/SMTP acceptance remain separate launch checks.

Checkout renewal consent and bank metadata are added by payments `0009_transaction_wallet_renewal_consent_at_and_more` and accounts `0015_bankaccount_account_type_bankaccount_bank_name_and_more`. Both are additive; historical purchases keep empty renewal consent and historical bank records retain their original required details.

15 November 2026 verification: 221 backend tests pass on SQLite, and the same suite passes on PostgreSQL with one host Node syntax check skipped in the Python container. All 62 desktop/mobile browser cases and 10 payment client tests pass. Both database migrations were rehearsed on copies, private backups were saved under `.local/checkout-bank-backups/`, and every original business/account column and row matched after migration. The managed Auth0 preview was restarted and its creator page returned HTTP 200. No live payments, payouts or provider login were performed.
