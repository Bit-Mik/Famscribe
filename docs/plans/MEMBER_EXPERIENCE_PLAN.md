# Member experience development plan

Updated 15 November 2026. This extends `NEXT_PHASE_PLAN.md` and brings the member experience forward alongside creator publishing. Famscribe serves people who browse, buy and consume work, including people who also publish as creators.

## Product direction

One person should be able to explore, join memberships, buy downloads, read/watch content and contact creators without setting up a creator page. Becoming a creator is an optional addition to the account. Creator and member views have different navigation; switching views does not change purchases, membership access or staff permissions.

Member journey: discover a creator → understand the offer → sign in → buy/join → open the promised work → return to new and older content → renew intentionally or get help. A free visitor should be able to browse public work before signing in. A member does not need creator identity verification or bank details.

## Delivered in this change

- One public **Sign in** for everyone, defaulting to Member view. New email/Google sign-in creates a normal account only after proof. Existing creator passwords use the same page. Staff administration uses the separate direct `/admin/` login and has no website menu link.
- **Start creating** collects a name, chosen page address, description and explicit publishing confirmation before adding a Creator to the same account. Existing wallet credit, purchases and memberships remain attached; identity and bank approval are separate steps.
- Shared hamburger menu with **Creator / Member** buttons for people with creator access. The selected view stays selected when browsing public pages and on refresh. Visiting an explicit studio or library URL shows the navigation appropriate to that page.
- Creator → Member opens Explore immediately, preserving the signed-in account's purchases and wallet. My library remains in the hamburger. A creator signed in with a password can use their unique managed account email without requesting another link. Ambiguous/missing emails require proof before private library access. An already verified member session retains its own identity; identities and purchase histories are not merged silently.
- A member whose verified email uniquely belongs to an eligible existing creator can explicitly switch into that creator account. This does not create another creator page. Email-only switching cannot open staff, inactive, closed or ambiguous creator accounts. Switching preserves the age of authentication for sensitive actions.
- Ordinary members see **Explore, My library, My memberships, My downloads, Payment history, Wallet, Help, Contact support**, and optional **Start creating**. Studio finance and publishing controls are absent from their menu. Existing tab links work on refresh and when clicked from within the library.
- Signing out clears both current sign-in contexts. The member library uses the shared dashboard shell and readable membership/payment language.

The remaining items below are planned, not implemented by the account/navigation changes.

## Member navigation and pages

Primary navigation after the first member build: **Explore · Home · Library · Inbox · Account**. The hamburger keeps view switching, detailed library destinations, help and sign-out. On small screens, introduce a compact bottom navigation only after testing it with the content reader and media controls.

| Area | What members need | First release | Later additions |
|---|---|---|---|
| Member home | A reason to return and an immediate route into owned content | Recent accessible posts from joined creators, active memberships, purchased downloads and a useful empty state | Continue reading/watching, followed public creators and personalised controls |
| Explore | Find worthwhile creators before buying | Search, creator profiles, public samples, clear membership benefits/price/term and an obvious route back to the library | Categories, editorial collections and follows; recommendations after observing real use |
| Library | Find everything they have bought | Separate member posts, memberships and downloads; creator filter, search, pagination and stable links | Collections, saved work and reading history |
| My memberships | Understand precisely what is accessible | Group by creator and exact tier; active/upcoming/expired/ended states, start/end times, member archive link, intentional renewal and related purchases | Upgrade tools only after tier inclusion and proration rules are settled |
| Downloads | Open and re-download purchased files | One card per purchased item, file information, download action, purchase/help link and explanation when access is unavailable | File version history and accessible previews where creators provide them |
| Content reader | Enjoy the work on desktop and phone | Readable text, clear creator/tier context, safe image/video/audio playback, accessible controls, back-to-library and expired/locked explanations | Captions/transcripts, collections and privately stored reading progress |
| Inbox | Find all creator conversations | Index over existing member chats; last message, unread state, draft recovery, current messaging price and purchase reference | Notification preferences, reply reminders and blocking/reporting improvements |
| Purchases | Understand payment status and solve access problems | Purchase history with accurate pending/confirmed/refunded/disputed states, original payment recovery, item access and linked support | Downloadable receipts once issuer/tax wording is agreed |
| Account | Manage the member account without creator setup | Display name/avatar, sign-in methods, verified email, sign-out, help and privacy controls | Verified email changes, active-session management, export and account closure with retained purchase records |
| Wallet | Pay and renew with prepaid site credit | Implemented balance/activity, funding recovery, wallet purchases/messages, explicit renewal consent/cancellation and operator refund/review; local funds are sample only | Real-provider and PostgreSQL acceptance, production scheduler/monitoring and final credit/refund terms |
| Help and support | Get a response without losing the purchase context | Implemented private purchase-linked/general tickets, full member/team conversation, follow-ups and reopening, visible response/status and FAQ | Assignment/escalation, notifications, clear response targets and reporting queues |
| Notifications | Know when new work or replies arrive | In-app replies and new member posts once reliable event delivery exists | Opt-in email and expiry reminders, per-creator controls, digest and quiet-hour preferences |
| Following and saves | Stay connected without buying immediately | Follow public creators and private bookmarks after the core return journey works | A chronological public feed and saved collections |

Do not advertise pages or controls before they work. The current menu links only to implemented screens.

## Delivery order

### 1. Returning-member foundation — next implementation batch

Build member Home and a grouped Library from real access rules. Separate content cards from payment rows so renewals and retries do not create repeated library items. Add exact-tier membership archive links and search/filter controls. Keep the current buyer-settings URL working as the library while introducing clean member routes with compatible redirects.

Content cards should explain the creator, title, content type and publication date, with an immediate open action. Expired memberships remain visible in membership history with a renewal option, but their private posts/media do not enter the accessible feed. Refunded/disputed purchases show an explanation and support link rather than a broken download.

**Complete when:** a returning member on another device can find recent and older entitled content, download their purchases, see an upcoming renewal separately and understand why unavailable content cannot open. Pure members and creator-members pass the same journey.

### 2. Inbox and member account

Add the member conversation index and dedicated account settings. Preserve existing message-payment, delivery and draft behavior. Show the price before a paid message, distinguish purchasing message delivery from receiving a guaranteed reply, and connect unresolved cases to support. Add reporting/blocking with an operator queue before expanding social interaction.

Introduce a durable link between the verified member identity and the account so future email changes retain purchase access and creator/member switching survives across devices. Prepare a migration that links only proven, unambiguous identities; preserve the original purchaser email as a historical financial field. Do not merge purchases based on an unverified address or create creator profiles for normal members. Handle duplicate legacy emails through a reviewable recovery flow.

**Complete when:** members can find their conversations, see unread replies, manage their account, and switch roles without duplicate accounts or losing purchases. Changing an email requires proof and does not reassign another person's history.

### 3. Reliable communication and purchase documents

Configure and accept real email delivery, then add a durable outbox with bounded retries and deduplication. Send purchase/access confirmations and optional membership-expiry reminders. Add in-app notifications first, with clear read states and preferences. Receipt wording and contents must match the agreed issuer and legal/tax rules.

**Complete when:** failed delivery is visible to operators, retries do not duplicate messages, preferences are respected and notification previews contain no unauthorised member content. Do not depend on email delivery to open a confirmed purchase in the library.

### 4. Retention and discovery

Add private saves, persistent free follows, public followed-creator feeds and useful categories/collections. A follow does not grant membership content and does not expire after 30 days. Saving a paid post does not bypass access checks. Introduce reading/watching progress only with consent-conscious storage and explicit controls.

**Complete when:** members can return to saved and followed work, and creators can observe member return and intentional renewals without exposing private consumption history.

## Content and purchase rules to preserve

- Memberships grant fixed 30-day access. Manual renewal remains available; explicitly authorised prepaid-wallet auto-renew is now implemented, with insufficient-funds/price-change stops and cancellation that keeps current access. Show exact access times using the displayed timezone. Live funding stays disabled until acceptance; local credit is sample only.
- Access is tied to the purchased tier. A higher price does not imply access to other tiers. State included content and separately sold downloads before checkout.
- Purchase confirmation, refunds, disputes, expiry and revocation control every feed, archive, attachment, notification and download. Views and bookmarks never grant access.
- Current creator owners can preview their own work even in member navigation. Buying another creator's work follows ordinary member entitlement rules.
- Ending remaining membership access is different from cancelling a future automatic charge or receiving a refund. Explain the current effect before confirmation.
- Retained member archive access after creator closure follows the existing active-period rules. Define remedies for deleted/promised work and non-delivery before making new guarantees.
- Keep purchase status/recovery tied to the original order; avoid encouraging duplicate payment attempts when confirmation is uncertain.

## Experience requirements

- Plain labels such as **My library**, **Membership ends**, **Open content**, **Download**, and **Get help**. Avoid payment/provider terminology in normal navigation.
- Visible selected view, recognisable active navigation, working back/refresh links, long-title/email handling, dark/light contrast and useful loading/error/empty states.
- Keyboard and screen-reader navigation, labelled forms, focus recovery after dialogs, accessible tabs and readable media controls. Test reported 894×876 and narrow mobile layouts.
- Guests see public work and sign-in options; signed-in members see their own library and clear next steps. Do not ask ordinary members for creator KYC or payout setup.
- Show the actual payment status with matching wording/color. Do not label an unissued invoice or pending payment as a receipt/confirmed purchase.

## Decisions that need to be settled before the dependent feature

1. Who issues receipts/tax invoices, who pays provider charges, and how refunds/non-delivery are handled.
2. Whether higher tiers include lower-tier work and how a membership upgrade changes access/time/price.
3. Creator reply expectations and remedies for unresolved paid messages.
4. What member account closure retains, and how exports/email changes preserve purchase history safely.
5. Which communications are transactional versus optional, and which preferences apply.

Independent member Home/Library work can proceed before these decisions; do not publish promises or implement financial behavior that depends on an undecided policy.

## Verification and launch

Test guest, pure member, creator-member and staff boundaries; password, verified email and Google flows; ambiguous legacy emails; active/upcoming/expired/refunded/disputed content; creator closure; lost/pending checkout; downloads and conversation privacy. Include refresh/back navigation, desktop/mobile, dark/light and keyboard operation.

Track confirmed-purchase-to-content success, time to find a purchase, 7/30-day member return, intentional renewal, download failures and purchase-linked support resolution. Exclude free joins, fixtures and owner previews from paid conversion. Do not send purchaser emails or protected content into analytics events.

Existing paid-launch dependencies remain: accepted SMTP and provider integration, remote CI, PostgreSQL/HTTPS staging, restoration/rollback, reconciliation and staffed support/policy ownership. The member interface can be built and tested locally while those are completed.

## Connection to the broader plan

Bring the member Home/Library and Inbox portion of **Batch B** in `NEXT_PHASE_PLAN.md` forward as the next product priority alongside creator drafts/autosave. Batch C supplies reliable receipts/notifications. Batch D supplies saves/follows/discovery improvements. The first Batch A detail pages and purchase-linked support are already available; use them as the destinations for member content and help.
