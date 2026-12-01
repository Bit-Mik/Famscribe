# Versioned JSON API

The browser uses Django session cookies and includes the active CSRF token in the `X-CSRFToken` header for POST requests. Use `Content-Type: application/json` when sending a JSON object. Checkout and wallet operations take the verified buyer identity from the session.

| Method | Path | Result |
| --- | --- | --- |
| GET | `/api/v1/accounts/page-address/?name=...` | Available page-address suggestion for the signed-in member |
| POST | `/api/v1/accounts/password-check/` | Password rule results for the supplied `password`, `username`, and `email` |
| POST | `/api/v1/payments/checkout/` | Checkout details, a recovery URL, and immediate access for completed purchases |
| POST | `/api/v1/payments/verify/` | Payment confirmation or HTTP 202 while capture is pending |
| POST | `/api/v1/payments/wallet/fund/` | Wallet funding order and recovery URL |

Create a checkout with one `tier_id` or `product_id`. Wallet purchases also use `payment_method: "wallet"`, a repeatable UUID `request_key`, and an `expected_amount` in integer paise. Verification uses the order ID, payment ID and signature returned by Razorpay. Wallet funding takes an INR `amount` and a repeatable UUID `request_key`.

## Errors and retries

JSON errors provide a human-readable `error` and a stable `code`. Existing recovery fields such as `signin_required` are included where applicable. For example, a signed-out checkout returns HTTP 401.

```json
{
    "error": "Sign in to complete your purchase.",
    "code": "authentication_required",
    "signin_required": true
}
```

Invalid input returns 400, CSRF rejection returns 403, unavailable resources return 404, and unsupported methods return 405 with the `Allow` header. Rate limits use 429 and temporary provider failures use 503. Unexpected server failures use a generic 500 response. A pending capture uses the existing purchase recovery URL and original order.

Register new JSON routes in the owning app's `api_urls.py`. Existing checkout and account URLs forward to the same handlers. Provider webhooks retain their separately authenticated routes.
