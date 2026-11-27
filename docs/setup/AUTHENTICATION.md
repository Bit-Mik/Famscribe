# Shared account sign-in setup

## Auth0 (current provider)

Auth0 Universal Login is now the preferred public provider. When `AUTH0_DOMAIN`, `AUTH0_CLIENT_ID` and `AUTH0_CLIENT_SECRET` are configured, the shared sign-in page offers only **Continue with Google** and **Sign in or create an account**. Password login and signup happen on Auth0's hosted screen; the local password and email-link panels are removed from this public page. Direct Google and local forms remain a development/legacy fallback when Auth0 is absent; stored identities and old routes are preserved.

Configure an Auth0 **Regular Web Application**:

| Setting | Local value |
| --- | --- |
| Allowed Callback URLs | `http://127.0.0.1:8088/creator/auth/auth0/callback/` |
| Allowed Logout URLs | `http://127.0.0.1:8088/` |
| Allowed Web Origins | `http://127.0.0.1:8088` |
| Application Login URI | Leave empty locally; production may use `https://<your-domain>/creator/auth/sign-in/` |
| Signing algorithm | RS256 |
| Enabled connections | `google-oauth2` and your email/password database connection |

Put the three Auth0 values in the private `.env`. `AUTH0_DOMAIN` is a hostname without `https://`, a port or a path. `AUTH0_SECRET` is not used by this Django integration; the existing private Django session key remains authoritative. Configure your own Google credentials inside Auth0's Google connection for production. Auth0 handles new database signups and email verification; Famscribe sends no additional sign-in email on successful Google login.

Auth0 requires HTTPS for the optional **Application Login URI**, even for local testing. Leave that field blank for the HTTP preview. The localhost HTTP **Allowed Callback URLs** value above is a separate setting. Enter dashboard URLs as plain text, without Markdown brackets.

Prepared [hosted login branding and password settings](auth0/README.md) match the
website's dark theme and lowercase wordmark. Auth0's Flexible Password Policy can
require 8 characters and all four character types. These settings are configured
in Auth0, not in Django; they require dashboard or tenant management access.
The installed MCP server's scope picker does not expose connection, branding or
prompt permissions. Its Forms tools do not manage Universal Login themes. Use the
dashboard or appropriately scoped Management API access for these changes.

```bash
.venv/bin/python scripts/dev.py stop
.venv/bin/python scripts/dev.py start --port 8088 --exact-port --auth0-config .env
```

The runner imports only the three Auth0 keys. Payments, payouts, cloud storage and the working database stay isolated. Production needs separate HTTPS callback/logout origins. Local Docker staging intentionally disables external providers and cannot reach Auth0.

The flow uses CSRF-protected POST initiation, single-use state, nonce, PKCE and a 10-minute window. Fixed tenant endpoints have timeouts, response-size checks and no redirects. PyJWT verifies RS256 signing, issuer, audience, authorized party, timestamps and account claims. Provider tokens never enter the session. Only a stable issuer/subject binding is persisted against the existing User.

New verified users enter member view without Creator/staff privileges. Existing or retained accounts confirm their original password or email proof once before linking Auth0. Matching email strings alone cannot claim wallet/purchase ownership. Subsequent provider email changes leave original ownership intact. Blocked, staff and ambiguous accounts cannot link through public login. Auth0 logout clears both local and provider sessions.

Existing Famscribe passwords have **not** been migrated into Auth0. After a provider callback detects an existing account or retained buyer history, it opens `/creator/auth/confirm-account/` for one-time original-password confirmation, with email proof available for accounts without passwords. This screen requires a pending provider flow no older than 15 minutes, preserves the requested return page and keeps purchases/wallet ownership checks intact. It is separate from ordinary sign-in. Linking separate Auth0 Google/database identities requires original-account proof; tenant-level linking is a separate operation requiring authentication of both identities.

### MCP management setup

The requested server is added and verified in Codex's global MCP configuration:

```toml
[mcp_servers.auth0]
command = "npx"
args = ["-y", "@auth0/auth0-mcp-server", "run"]
```

The MCP server administers Auth0; website users authenticate through Universal Login. Restart Codex and complete tenant authorization using the official setup (`npx @auth0/auth0-mcp-server init`) before using management tools. Website client credentials do not authorize Management API access. No tenant application or connection was changed during this task.

Sources: [Auth0 MCP setup](https://github.com/auth0/auth0-mcp-server), [Django authentication](https://developer.auth0.com/resources/guides/web-app/django/basic-authentication), [Account linking](https://auth0.com/docs/manage-users/user-accounts/user-account-linking/link-user-accounts), [Codex MCP configuration](https://developers.openai.com/codex/mcp).

## Preserved account flows

Updated 15 November 2026. Famscribe has one public sign-in flow at `/creator/auth/sign-in/`, offering Google and hosted Auth0 login when configured. Local password/email forms appear only when Auth0 is absent or on the separate original-account confirmation screen. Old creator login/email URLs redirect to the shared screen. Every successful public sign-in selects member view by default; an explicit return destination can still open a requested page. Choosing Member in the hamburger redirects directly to Explore.

## Member first, creator by choice

Email/Google proof creates a normal account with no creator profile, staff privileges or usable password. Existing local password accounts confirm with either their email or username when linking a provider; deployments without Auth0 retain **Use a password**. The original verified member identity continues to own purchases and wallet records. Existing unambiguous accounts are reused, and concurrent registration is serialized by the existing per-email lock. Missing, duplicate, inactive, closed or staff account matches never grant creator or admin privileges through email proof.

**Start creating** opens `/creator/account/start-creating/`. Guests sign in first; members fill in their name, public page address, description of their work and explicit publishing choice. Valid submission adds a Creator profile to that same account. It does not create another member identity, migrate purchases, mint wallet credit, approve KYC or approve a bank. Existing creators can use the hamburger toggle to switch between Member and Creator. Identity and bank review remain required before payments/payouts under the existing rules.

The page address is filled automatically and updates from the creator's name until they edit it. Names that are already taken, reserved, too short or cannot form an address receive a usable alternative. Leaving the address blank also works without JavaScript. A custom address stays unchanged when the name changes and remains subject to availability checks. Automatic addresses retry if another creator claims the same address during submission. Suggestions do not reserve names or create accounts. Creators can change the address later in creator settings.

Auth0 sign-in already establishes the verified member identity used by checkout. Signed-in profile checkout uses that account without another email field or email-link request. Guests go to the shared sign-in page and return to the creator profile. The legacy email modal is retained only when Auth0 is disabled. Checkout ignores submitted email claims and derives purchase/wallet ownership from the verified session.

No admin link appears in the public website or creator/member navigation, including when staff visit the public site. Operators open `/admin/` directly. Django staff/model permissions continue to protect all admin pages. Public password and email sign-in cannot authenticate a staff/superuser as an administrator; admin login remains separate.

## Email links

Links are single-use and expire after 15 minutes. New accounts are created only after proof, never just from requesting a link. Previously issued creator activation links still activate an already submitted pending profile; previously issued email creator-signup links now establish a member account and require creator setup. Unknown and known public email requests receive the same message.

Configure SMTP and `PUBLIC_BASE_URL` for a real environment. Local demo emails are written privately to `.local/demo/emails/`; they are not delivered to Gmail or another external inbox. Never commit these files or tokens. Existing demo email/password and user data are retained.

## Google

Create an OAuth **Web application** in Google Cloud, configure the consent screen and register this exact authorized redirect URI:

`<PUBLIC_BASE_URL>/creator/auth/google/callback/`

Set both `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in the deployment's private environment, then restart. The button is hidden if either is absent. Do not put secrets into templates, JavaScript, Git or chat. Local demo/staging leave Google disabled by default; the explicit local demo opt-in is described below. Browser tests use fake accounts only in the disposable test process.

Google uses single-use session state, nonce, PKCE and a 10-minute initiation limit. Official `google-auth` verification checks the signed token; extra checks constrain issuer, audience, authorized party, expiry, verified email and nonce. Tokens are discarded. Fixed token/certificate endpoints use bounded timeouts without redirects.

A linked stable Google identifier opens its original account and original member email, preserving purchases/wallet if the provider's email changes. Verified Gmail and Google Workspace tokens prove current email ownership, so a unique eligible existing account can connect Google and sign in directly without any Famscribe email. New accounts also sign in directly. A Google account using a third-party email cannot automatically claim an existing account or retained buyer history: one existing-password confirmation links it, with a fresh email link as the fallback for accounts without passwords. Staff, inactive, closed and ambiguous accounts remain blocked. This follows [Google's guidance on authoritative email ownership](https://developers.google.com/identity/gsi/web/guides/verify-google-id-token). User-controlled creator/buyer intent cannot auto-create a Creator profile or grant another role.

For the local preview, create an External Google OAuth Web application, configure branding/audience and add your test Google accounts if the consent app is in testing. Register the exact redirect `http://127.0.0.1:8088/creator/auth/google/callback/` (an optional JavaScript origin is `http://127.0.0.1:8088`). Add `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` to the private project `.env`; do not commit or paste the secret. Start the isolated demo with explicit OAuth opt-in:

```bash
.venv/bin/python scripts/dev.py stop
.venv/bin/python scripts/dev.py start --port 8088 --exact-port --google-config .env
```

The runner imports only the two Google keys from this file. Payments, payouts, cloud storage and the working database remain isolated/disabled under demo settings. A normal start without `--google-config` keeps real Google disabled. Production reads Google keys from its private environment and requires the HTTPS production callback to be registered separately. The local Docker staging stack deliberately disables Google and external network access.

Passwordless creator closure still needs recent authentication and typed account email. View switching/setup preserves authentication age rather than turning a click into fresh proof. Password accounts use their current password for closure; financial and purchase history remain retained.

## Passwords and verification

Existing passwords and password recovery remain supported. The configured Django password validators and bounded, CSRF-protected password-check endpoint remain available. New email/Google accounts do not need to invent another password at signup. The previous creator password-signup form is replaced by verified member sign-in plus explicit creator details.

Backend checks cover member-first email/Google/password sign-in, account reuse, creator setup validation/CSRF, unchanged wallet/purchases, blocked identities, stable Google linking, legacy activation, password recovery, and hidden/protected administration. Browser checks cover desktop/mobile member-first login, explicit publishing setup, switching, menu visibility and the existing content/payment/support journeys.

Real Google consent/login and SMTP delivery still require provider acceptance. No SMS OTP service is configured.
