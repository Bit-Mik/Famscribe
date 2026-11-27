# Razorpay checkout

Famscribe uses Razorpay Standard Checkout for memberships, paid downloads and messages.
The server calculates prices in integer paise, creates an order and verifies the signed
checkout response against the stored order. It then fetches the payment from Razorpay;
only a captured payment with the matching order, amount and currency unlocks access.
Buyers need to sign in, but do not need identity verification or bank details. Creators
must have approved identity verification to accept paid purchases.

## Local test setup

1. In the Razorpay Dashboard, switch to **Test Mode** and generate API keys.
2. Save these in the private project `.env`. Never commit the file:

   ```dotenv
   RAZORPAY_KEY_ID=rzp_test_your_key_id
   RAZORPAY_KEY_SECRET=your_test_key_secret
   RAZORPAY_ROUTE_ENABLED=False
   ```

3. Set payment capture to **automatic** in the Razorpay Dashboard. An authorized payment
   alone does not unlock content. If capture is delayed, the buyer can check the existing
   purchase status; scheduled reconciliation or a capture webhook also completes it.
4. Restart the managed preview with explicit test checkout enabled:

   ```bash
   .venv/bin/python scripts/dev.py stop
   .venv/bin/python scripts/dev.py start --port 8088 --exact-port --auth0-config .env --razorpay-test-config .env
   ```

   Omit `--auth0-config .env` if Auth0 is not configured. The runner accepts only test
   checkout keys and reads only the requested provider credentials from this file.
   Database, uploads, email, cloud storage and payouts remain isolated in the demo.
   Starting without `--razorpay-test-config` disables provider payments again.
5. Open `http://127.0.0.1:8088/`, sign in, and choose a paid item from an approved creator.
   Checkout displays **Test checkout — no real money is charged**. Use Razorpay's current
   [test payment details](https://razorpay.com/docs/payments/payment-gateway/web-integration/standard/integration-steps/)
   to complete the hosted checkout. Confirm the purchase unlocks only after server verification.

Test purchases keep their test marker permanently, including after configuration switches
to live keys. They can grant test access but cannot become payout earnings. Test credentials
do not activate RazorpayX, approve bank details or bypass creator verification.

## Webhooks and recovery

The webhook endpoint is `/payments/webhook/razorpay/`. Register the full URL on an authorized
public HTTPS staging host in the **Test Mode** Dashboard. Localhost cannot receive Razorpay
webhooks; the browser handler and authenticated purchase-status check work locally.

Choose a separate webhook signing secret, save it as `RAZORPAY_WEBHOOK_SECRET` in `.env`, and
restart the app. This secret is not the API key secret. Subscribe to `payment.captured`,
`payment.failed`, `refund.processed`, `payment.refunded` and supported `payment.dispute.*`
events. Events are signature checked against the raw body, recorded durably and processed
idempotently. Failed reconciliation remains retryable. Subscribe to `transfer.processed`
and `transfer.reversed` as well if using Route.

For missed browser callbacks or webhooks, run the existing `reconcile_payments` command in
the same configured environment as the app, or use **Check payment status** in the buyer's
purchase history. It reads the existing order; it never creates another payment.

## Route, wallet renewals and payouts

Standard gateway capture does not call the Route API. Set `RAZORPAY_ROUTE_ENABLED=True`
only for an account using Route, including an existing account with historical transfers.
In that mode capture also requires complete transfer reconciliation. Turning Route off
preserves recorded transfer deductions, and signed transfer events continue to reconcile
them. Investigate any historical transfers before enabling withdrawals.

Membership auto-renew uses the separately consented prepaid Famscribe wallet every 30 days.
This integration does not create a recurring card or UPI mandate. Demo wallet credit remains
sample credit; provider wallet funding remains a separate, verified funding flow.
Test gateway payments are refused for real wallet funding and funding reconciliation,
so test credit cannot be converted into creator payout earnings through wallet purchases.

RazorpayX bank verification and creator payouts use separate credentials and product
activation. Keep payouts disabled while testing checkout.

## Acceptance checks

Automated tests cover order failures, ownership and signature checks, pending versus captured
payments, duplicate capture events, refunds/disputes, Route reconciliation failures and
permanent exclusion of test payments from payout balances. Browser tests use disposable
data and simulated provider responses; they do not prove the real account is configured.
Before launch, separately complete a real Razorpay test checkout and verify a signed capture
webhook on HTTPS staging, including cancellation, retry and delayed capture.

Reference: [Razorpay Standard Checkout integration](https://razorpay.com/docs/payments/payment-gateway/web-integration/standard/integration-steps/).
