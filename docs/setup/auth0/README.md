# Famscribe hosted sign-in appearance and password rules

These settings are prepared for **famscribe.us.auth0.com**. They have not been
published to Auth0. Website login credentials cannot change tenant settings;
use your Auth0 Dashboard or a Management API token with the required permissions.

The installed `@auth0/auth0-mcp-server` supports applications, Actions, resource
servers, logs and Forms. Its scope picker does not offer database-connection,
branding or prompt permissions. Auth0 Forms are separate from Universal Login
themes, so authorizing the listed Forms scopes will not enable these changes.
For API-based configuration, grant `read:connections`, `update:connections`,
`read:branding`, `update:branding`, `read:prompts` and `update:prompts`. Keep the
Management API token in the private `.env` as `AUTH0_MANAGEMENT_TOKEN`, never in chat.

Open `preview.html` for the proposed appearance. It is a static design preview;
Auth0 renders and validates the actual signup form after its settings are published.

## Password: 8 characters and all four character types

In [Auth0 Dashboard](https://manage.auth0.com), open **Authentication → Database**
and choose the database connection enabled for Famscribe (often named
**Username-Password-Authentication**).

1. Open **Authentication Methods → Password → Configure**.
2. Activate **Flexible Password Policy** if it is not already active. This requires
   Universal Login and Auth0's user store. A custom password reset screen must not
   be configured; inspect that setting before enabling the policy.
3. Under **Composition**, set **Minimum password length** to **8**.
4. Under **Required password options**, enable each individual rule:
   **uppercase letter**, **lowercase letter**, **number**, **special character**.
   The “at least 3 of 4” option does not enforce all four requirements.
5. Save. Keep existing password history, dictionary, profile-data and other
   security settings unless you intentionally change them.
6. Start a fresh signup from Famscribe and check the requirements shown by Auth0.
   Reject a seven-character password and passwords missing any one required type.

These requirements apply to Auth0 email/password signup and password changes.
Google passwords are controlled by Google. Changing Django's password validators
does not change the hosted Auth0 signup screen.

Reference: [Auth0 Flexible Password Policy](https://auth0.com/docs/authenticate/database-connections/flexible-password-policy).

## Appearance and logo

Open **Branding → Universal Login → Update branding theme**. Use these values to
match the website's dark appearance:

| Element | Value |
| --- | --- |
| Page background | `#09090b` |
| Widget background | `#18181b` |
| Widget border | `#27272a` |
| Heading and field text | `#fafafa` |
| Body, placeholders and icons | `#a1a1aa` |
| Field background / border | `#18181b` / `#3f3f46` |
| Primary button / label | `#f4f4f5` / `#18181b` |
| Secondary button border | `#3f3f46` |
| Error / success | `#f87171` / `#34d399` |
| Field and button corners | 12px |
| Widget corners | 24px |
| Widget border | 1px; shadow off |

The site's logo is the lowercase **famscribe** wordmark. Its reusable SVG is at
`apps/common/static/common/branding/famscribe-wordmark.svg`. It uses light lettering
for the dark widget. Set **Logo position** to **center** and **Logo height** to **40px**.

Auth0 needs the logo at a public HTTPS URL. Once static files are hosted, use the
HTTPS address of `/static/common/branding/famscribe-wordmark.svg` in **Logo URL**.
The local `127.0.0.1:8088` preview is not a public HTTPS asset host. Application
and organization logo overrides can also replace the tenant logo; inspect those
if the Auth0 icon persists.

For Inter typography, use a hosted Inter WOFF URL with CORS allowed under **Fonts**.
The file `branding-theme.json` contains the theme values for management access;
add `widget.logo_url` after hosting the SVG. Read the existing theme and merge these
fields into it to retain unrelated settings. Publish only to the intended tenant.

Under **Branding → Universal Login → Advanced Options → Custom Text**, choose the
signup prompt and use **Create your Famscribe account** as the title and
**Enjoy content from your favorite creators.** as the description. For sign-in,
use **Welcome back to Famscribe** and **Sign in to your account.** The Custom Text
editor may be accessed directly from the Universal Login page in newer dashboards.

Use **Save and Publish**, then **Try**, and check both signup and sign-in. This
basic theme works on the Auth0-hosted domain. Automatically following the site's
light/dark preference requires supported page-template customization and a custom
domain; it is not supplied by this static theme.

References: [Auth0 theme editor](https://auth0.com/docs/customize/login-pages/universal-login/customize-themes),
[Auth0 custom text](https://auth0.com/docs/customize/login-pages/universal-login/customize-text-elements).
