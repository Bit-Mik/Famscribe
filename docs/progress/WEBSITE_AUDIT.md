# Website audit — 18 November 2026

## Current findings recorded before repairs

The following issues were recorded after checking the existing workspace and before changing application code in this audit run.

| ID | Problem and evidence | Status |
| --- | --- | --- |
| F1 | Creator suspension does not hide direct public posts or free downloads. Four access assertions fail; media authorization also checks only `user.is_active` for public profile and listing images. | Fixed and verified |
| F2 | Signed-in dashboards, settings, profiles, the member library and message fragments lack private/no-store cache headers. Seven cache assertions fail. | Fixed and verified |
| F3 | Creator-owned archived membership/product covers return 404 in the editor. Both cover access assertions fail. | Fixed and verified |
| F4 | Analytics labels all active members as paid/recent payers and describes memberships as recurring subscribers, although the count includes free memberships and renewals are optional. | Fixed and verified |
| F5 | The pricing page says there is no automatic renewal while wallet auto-renew is available. The pricing regression fails. | Fixed and verified |
| F6 | Retrying a dismissed profile checkout creates a second provider order and loses the original recovery link. Both viewport tests record two order IDs. | Fixed and verified |
| F7 | Profile checkout stores uncertain payment state on the shared form, so switching items can disable the wrong purchase and retain another item's recovery link. Source inspection confirms state is not keyed by item. | Fixed and verified |
| F8 | On mobile, a persistent notification's dismiss button covers the profile checkout close button. The mobile trace reports the dismiss button intercepting clicks. | Fixed and verified |
| F9 | Profile checkout/sign-in panels lack dialog semantics, focus containment/restoration and an inert closed state. The dialog test fails in both viewports; closed panels also appear in full-page captures. | Fixed and verified |
| F10 | Profile product pagination ignores `tab=products`, returns to Posts, places the pager in the product grid and duplicates it in a separate footer. Both pagination tests fail. | Fixed and verified |
| F11 | Seven settings fields, both chat composers and three edit-page back links have no accessible names. Profile/settings images also omit alternative text. The page scans report 12 unnamed controls in each viewport; the additional scan finds the images. | Fixed and verified |
| F12 | Profile image controls clip the Adjust button at 320 px. Hidden upload labels cannot be reached by keyboard; the cropper lacks Escape/focus handling and an image-load error path. Screenshot and source inspection confirm these issues. | Fixed and verified |
| F13 | The profile payment-state regression selects every paid product, so shared publishing fixtures make it ambiguous before it can test the intended behavior. The desktop run reports a strict-locator error. | Fixed and verified |
| F14 | The wallet review table identifies buyers as `BuyerIdentity object (UUID)` instead of a readable email. The admin screenshot and missing model string representation confirm it. | Fixed and verified |

## Initial baseline and audit coverage

- Backend: 256 tests run; 15 failed assertions across five audit tests (F1–F5). Remaining application regressions complete successfully.
- Main browser suite: 92/102 checks pass across desktop and mobile. Ten failures cover F6, F8–F11 and F13; F7 is also confirmed in source.
- Separate Auth0 browser suite: all six checks pass against simulated provider responses.
- Ten payment-client tests, 16 runner tests, Django checks, migration drift, Ruff, Python formatting, Prettier and the asset build pass.
- Page scan: 13 public pages, 18 creator/member pages and seven staff pages in both viewport sizes and both themes. It checks local HTTP errors, browser errors, assets, control names, duplicate IDs and page overflow. Screenshots are inspected.
- Additional read-only scan: ten public pages and 13 creator/member pages at 320 px and 768 px, including embedded profiles and query-selected tabs. It checks browser errors, image loading/alternative text and overflow; the 320 px screenshots expose F12.
- Source review covers routing, authentication, account modes, publishing, protected delivery, checkout/recovery, memberships, wallet renewals, messages, identity/bank review, payouts and support.
- Browser baseline evidence is preserved at `/tmp/famscribe-audit-baseline/`; supplementary screenshots/findings are at `/tmp/famscribe-extra-audit/` for this local run.

## Repairs completed

| ID | Repair | Verification |
| --- | --- | --- |
| F1 | Apply creator availability checks to direct posts, free files, public profile/listing images, discovery and chat. Preserve owners' access and existing paid file entitlements. | Backend suspension/closure and entitlement regressions pass. |
| F2 | Add private/no-store cache headers to personalized non-streaming responses through shared middleware. Retain explicit streaming-file policies. | Private HTML, conversation fragments, personalized public pages and account JSON regressions pass. |
| F3 | Authorize owners to read archived listing covers with private caching. | Both archived cover regressions pass; anonymous requests remain denied. |
| F4 | Rename the member count and correct analytics/audience descriptions for free memberships and optional renewals. | Backend analytics regression and page scans pass. |
| F5 | Explain optional wallet auto-renewal when the wallet feature is enabled. | Pricing regression and page scans pass. |
| F6 | Save and reuse each item's original checkout order and recovery URL after provider dismissal. | Desktop/mobile retries each create only one order. |
| F7 | Keep busy, order, consent and confirmation state per item. Ignore delayed UI updates for closed or switched checkouts and retain completed purchase status. | Uncertain-state and delayed-order regressions pass in both viewports. |
| F8 | Place checkout notifications inside the dialog so they occupy normal flow and remain dismissible. Restore their normal location on close. | Mobile cancellation, recovery and close-button checks pass. |
| F9 | Reuse the shared dialog helper for profile checkout and sign-in. Add dialog names, inert closed panels, focus containment/restoration and Escape/backdrop dismissal. Make sign-in retries independent of payment state. | Profile and publishing focus regressions, full browser suite and Auth0 suite pass. |
| F10 | Read query-selected profile tabs, keep the pager outside the product grid and remove redundant footer navigation. | Product pagination preserves Products and its URL anchor on desktop/mobile. |
| F11 | Connect settings labels, name chat composers and edit-page back links, and provide image alternative text. | Public, creator/member and staff control scans pass; the supplementary image scan finds no missing descriptions. |
| F12 | Make image tools fit narrow screens and use real upload buttons. Validate formats/size, handle file/image/canvas failures, and support cropper focus, Escape, keyboard movement and zoom. Cancel pending callbacks safely. | Keyboard cropping, cancelled/reopened uploads, corrupt-image recovery, crop failure recovery and persisted image adjustment pass at 320 px. Screenshots inspected. |
| F13 | Select the fixture's Studio handbook explicitly in the payment-state regression. | The regression passes with the full suite's additional product fixtures. |
| F14 | Display buyer email through the buyer identity's string representation. | Wallet admin screenshot inspected; staff page scans and backend checks pass. |

During F7 verification, an added delayed-order test initially showed the original order changing another item's renewal checkbox. The response guards repair this additional case of the listed state-isolation problem; the final suite passes the regression on desktop and mobile.

## Final verification

- Backend: **258/258 tests pass**.
- Main browser suite: **108/108 checks pass**, across desktop and mobile, including all six added image/state regressions.
- Separate Auth0 browser suite: **6/6 checks pass**, using simulated provider responses.
- Payment client: **10/10 tests pass**. Development runner: **16/16 tests pass**.
- Asset build, Django system checks, migration drift check, Ruff, Python formatting, Prettier and diff whitespace checks pass.
- Supplementary scan: **46/46 page renders pass** at 320 px and 768 px, with no browser errors, broken images, missing image alternative text or horizontal page overflow.
- Fresh screenshots inspected for profile tabs, analytics, image upload/adjustment, the cropper and wallet administration, alongside the public, creator/member and staff page captures.
- Final browser reports and screenshots are preserved locally at `/tmp/famscribe-audit-final/main/` and `/tmp/famscribe-audit-final/auth0/`; supplementary evidence is at `/tmp/famscribe-audit-final/extra/`. Original baseline evidence remains at the paths recorded above.
- All 14 recorded findings are repaired in the workspace. No remaining failure was found in the exercised local flows.

Commands used for final verification:

```bash
LOAD_DOTENV=False .venv/bin/python manage.py test --settings=famscribe_project.settings_test --noinput
npm test
LOAD_DOTENV=False .venv/bin/python -m unittest discover -s scripts/tests
npm run build
LOAD_DOTENV=False .venv/bin/python manage.py check
LOAD_DOTENV=False .venv/bin/python manage.py makemigrations --check --dry-run
.venv/bin/python -m ruff check .
.venv/bin/python -m ruff format --check .
npm run format:check
git diff --check
PLAYWRIGHT_BROWSERS_PATH=/tmp/famscribe-playwright npm run test:e2e
FAMSCRIBE_E2E_AUTH0=1 PLAYWRIGHT_BROWSERS_PATH=/tmp/famscribe-playwright npm run test:e2e
```

## Earlier findings retained for comparison

| ID | Problem and evidence | Status |
| --- | --- | --- |
| A1 | A persistent notification intercepts clicks on the mobile checkout recovery link. The browser trace shows the notification intercepting pointer events until timeout. | Existing repair verified for recovery links; residual close-button obstruction is F8 |
| A2 | Post and membership creation templates hide their modal and omit bound title/body/description/benefits after a rejected submission. | Existing repair verified |
| A3 | Post editing uses `default:post.*` for empty bound values and selects the saved tier instead of the submitted tier. | Existing repair verified |
| A4 | Post, membership and settings templates print all form errors at page level, duplicating field warnings. | Existing repair verified |
| A5 | Creator post list/edit templates classify all non-MP4/WebM attachments as images, including accepted PDFs. Post picker accepts unsupported image/video formats and omits PDF. | Existing repair verified |
| A6 | Post and membership creation modals lack dialog semantics, Escape/focus containment/restoration; upload areas cannot be operated by keyboard. | Existing repair verified |
| A7 | Post cards display hard-coded zero likes and comments despite having no supporting feature or records. | Existing repair verified |
| A8 | Two upload browser checks measure transformed icon bounds during the modal's 300ms opening animation. CSS dimensions remain 16px; measurements were 15.27–15.76px. | Existing repair verified |
| A9 | The first rerun exposed an account-mode test race: it opens the menu before the creator redirect finishes, leaving the new page's menu closed. The mobile case passes; the desktop trace confirms the redirect. | Existing repair verified |
| A10 | New audit publishing checks used the shared Explore creator and changed the feed's expected count/order. All six repair checks passed, but three Explore checks failed. Use the existing separate per-viewport creator fixtures. | Existing repair verified |

## Historical coverage and baseline

- Source review: URL routing, account modes, Auth0 account linking, creator setup/settings, public discovery/offers, publishing, protected files, payment verification/recovery, wallet funding/renewals, chat, KYC/bank review, staff-only administration and support.
- Graphify code-only graph queried for auth, bank, checkout, member, post, product, support, wallet, renewal and validation. Templates require direct inspection because code-only extraction does not index their content.
- Backend baseline: 247 tests pass, templates compile, dashboard/member pages render and inline JavaScript parses.
- User-run browser baseline: 79/82 desktop/mobile checks pass. Failures are A1 and two A8 measurements. Expected denied-media and CSRF requests are security checks, not defects.
- Inspected browser screenshots: mobile payment recovery, private support conversation and wallet. Existing browser coverage also checks account menus, checkout, bank dialogs, theme, required fields, gated access and overflow.

## Verification boundaries

Browser reruns require a local test server and browser execution. The current run received execution approval and completed both browser suites; the earlier service-rate-limit restriction no longer blocks these checks. Live Auth0/provider acceptance and real payouts are outside the disposable test suite. Large direct uploads, object storage, malware scanning and video transcoding remain planned infrastructure work; current uploads are bounded to 100 MiB for products and 50 MiB for posts.

## Cleanup

This audit adds repairs and regression coverage without removing application code or stored records. Existing staged/unstaged work remains in place. Browser servers used disposable databases and uploads and stopped after their runs; verification artifacts are kept in `/tmp/famscribe-audit-final/`.

## Follow-up security repairs — 23 November 2026

This follow-up fixes the three locally reproduced issues supplied by the user, in their requested order. It is a focused repair, not a repeat of the earlier full website/browser audit.

| ID | Problem before repair | Repair and verification |
| --- | --- | --- |
| S1 | Cloud uploads from different creators reuse the same object key when their filenames match, replacing the earlier file. | `PrivateS3Storage` generates a UUID path for every new upload and disables overwrite. Seven regressions cover all eight upload fields, overlapping uploads, forced random-key collisions, existing legacy keys, filename limits and traversal rejection. Original download filenames and existing stored keys remain usable. |
| S2 | After password recovery, the old Django session can perform one buyer action before lazy authentication invalidates it. | `buyer_email()` resolves Django authentication before trusting a linked buyer identity. Six regressions cover the first private purchase/library request, the first membership cancellation, inactive accounts, fresh password sign-in and independently verified email sessions. |
| S3 | Cancellation only updates existing subscriptions, so cancelling during pending checkout leaves no withdrawal record and later capture restores renewal. | Both cancellation entry points use a shared service that persists a disabled subscription and its withdrawal timestamp, even before the first capture. Wallet and creator locks protect withdrawal and access changes together. Eight new regressions cover both entry points, delayed transaction creation/capture, disabled wallet configuration, newer explicit consent, buyer isolation, existing price/due-date preservation and validation failure without partial cancellation. The six previous checkout-renewal regressions also pass. |

Each original defect was reproduced by failing regression assertions before its repair. **21 new regression tests** were added. Final verification on the completed source:

- **279/279 backend tests pass**, including all cloud-storage, account-session and renewal regressions.
- Django system checks report no issues; migration drift reports **no changes detected**.
- Ruff lint passes; **172 Python files** pass the formatting check. Diff whitespace checks pass.

Validation used the trusted local launcher `/tmp/famscribe-security-fix-runner.py`. It runs an OS-enforced Bubblewrap sandbox with isolated network, PID, user and IPC namespaces, a read-only sanitized source copy and toolchain, and an empty environment populated from the launcher's explicit safe allowlist. Home, temporary files, caches, database and media are confined to disposable scratch. Limits are one CPU core, 120 CPU seconds, 180 seconds wall time, 1.5 GiB address space, 64 processes, 256 open files, 16 MiB per file, 128 MiB scratch and no core dumps. Only installed dependencies are used.

```bash
/usr/bin/python3 /tmp/famscribe-security-fix-runner.py manage.py test --settings=famscribe_project.settings_test --noinput -v 1
/usr/bin/python3 /tmp/famscribe-security-fix-runner.py --ruff check .
/usr/bin/python3 /tmp/famscribe-security-fix-runner.py --ruff format --check .
/usr/bin/python3 /tmp/famscribe-security-fix-runner.py manage.py makemigrations --check --dry-run --settings=famscribe_project.settings_test
git diff --check
```

Cloud objects and payment-provider responses were mocked; authentication and membership checks used disposable local records. No live banking operation, payment or real subsequent charge was attempted. The renewal evidence establishes the lost opt-out and verifies that delayed capture now preserves cancellation; it does not establish that a real later charge occurred. Production object storage/provider acceptance and PostgreSQL concurrency still require staging validation. Earlier browser-suite results above are historical; those suites were not rerun for this focused follow-up.
