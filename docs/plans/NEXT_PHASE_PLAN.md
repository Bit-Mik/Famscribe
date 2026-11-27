# Famscribe next phase: memberships for artists and content creators

**Current priority — 19 November 2026:** complete the database audit/migration rehearsal and banking workflow before public launch. The owner has purchased famscribe.in through GoDaddy and has not selected hosting. Follow [LAUNCH_READINESS_PLAN.md](LAUNCH_READINESS_PLAN.md) for the current delivery order and acceptance gates; this document retains the earlier product backlog.

Prepared 15 November 2026 from the current routes, models, templates, services, and Phase 2 progress notes.

Implementation update: prepaid wallet payments/optional renewals, audited creator/bank/wallet review and private support conversations are now available locally. See `WALLET_OPERATIONS.md` and `NEXT_PHASE_PROGRESS.md`; live funding remains disabled pending acceptance.

## Product direction

The first audience is **artists and content creators offering exclusive posts**, as selected by the owner. The next phase should help a creator turn interest in their work into a paid membership, deliver the promised content, and earn a renewal.

The main journey is:

**Discover a public post → visit the creator → understand the membership → join → access exclusive work → return for the next release → renew.**

Creators also need a complete journey: set up their page → publish a public sample and member content → share their page → receive a confirmed sale → understand fees → receive a reconciled payout.

Keep memberships and exclusive content central. Digital downloads are a useful second income stream. Paid messages are optional and need clear expectations about what the buyer receives. Initially, help creators bring their existing Instagram/YouTube audience to a convincing Famscribe page; Explore will become more valuable as the catalogue grows.

Keep the new Explore experience. Add a dedicated creator-acquisition page rather than replacing Explore with a marketing homepage.

## What already exists

| Area | Current implementation | Remaining gap |
|---|---|---|
| Discovery | Responsive Explore grid, search, media filters, creator list, post previews, pagination and shareable post pages | No follow/save relationship, topic categories or personalized feed |
| Creator storefront | Profile, bio, social links, protected posts/products, public teasers and direct membership/post detail links | Needs a clearer membership pitch and featured work |
| Memberships | Up to four active tiers; fixed 30-day access; free/paid tiers; manual renewal and optional authorised wallet renewal | Real wallet funding and scheduler acceptance, renewal communication, and explicit tier inclusion/upgrade rules |
| Publishing | Plain-text posts with one media attachment, a public or single-tier audience, and separate public previews | No draft state, autosave, scheduling or galleries |
| Commerce | Checkout, capture verification, membership access, digital delivery, payment status/recheck, refund/dispute state handling | External provider acceptance, real email delivery and operational reconciliation remain launch dependencies |
| Supporter area | Downloads, membership states/expiry, payment history, status links, per-creator chat | Transaction-based library can repeat items; no consolidated member feed or supporter inbox; receipt documents are missing |
| Creator operations | Setup checklist, profile/listing editors, earnings, audience, analytics and payout request pages | More useful publishing guidance, sales detail, performance measurement, verification feedback and payout explanations |
| Platform operations | Admin review queues, audited creator/bank/wallet actions, private support conversations, bounded reconciliation/renewal commands and local tests | Report/assignment workflows, production job visibility and verified production procedures |

Implementation is not the same as production acceptance. The last recorded Phase 2 state still has remote CI, Docker/PostgreSQL staging, real SMTP/provider acceptance and historical transaction review outstanding. Reconfirm their status before release; this planning pass did not rerun external integrations.

## Priority rules

- **P0 — before accepting real payments:** money/access correctness, understandable terms, dependable delivery and a usable support path.
- **P1 — next product build:** the pages and tools needed to publish, sell and consume exclusive content well.
- **P2 — after initial member use:** improve discovery, retention and creator growth using observed demand.

A priority describes the need, not a promise to build every item in the first batch. Product improvements can proceed while external payment/staging dependencies are being completed.

## Pages to add or substantially improve

Paths below are proposed. Preserve current URLs or provide redirects when moving existing screens.

| Page | New or existing | Priority | Minimum useful version |
|---|---|---|---|
| For creators — `/for-creators/` | New | P1 | Explain exclusive posts and memberships, show a real example page, explain setup and payouts, and provide a visible “Start creating” action |
| Pricing and fees — `/pricing/` | New; can begin as a section of For creators | P0 | Explain the current 15% platform commission, who bears other charges, withdrawal conditions and a worked take-home example |
| Creator profile — `/creator/<slug>/` | Improve | P1 | Strong introduction, selected public work, featured membership, clear benefits and posting expectations, prominent “Join membership” and later “Follow” actions |
| Membership details — `/creator/<slug>/memberships/<id>/` | New | P1 | Price, 30-day term, exact included content, public samples, archive-access rules, current membership/renewal state, refund/support links and checkout |
| Individual post — `/creator/<slug>/posts/<id>/` | New | P1 | A shareable URL that works on refresh; public teaser for nonmembers; full text/media only for entitled viewers; join or open-content action as appropriate |
| Member home — `/library/` | Extend existing supporter area | P1 | Recent accessible posts from joined creators, links into each membership, downloadable purchases, useful empty states and search |
| My memberships — `/memberships/` | Extract/improve existing tab | P0/P1 | Group access by creator/tier; show active/upcoming/expired states, precise expiry and renewal action; keep individual payment history separate |
| Purchase and receipt — existing `/payments/purchases/<reference>/` | Extend | P0 | Existing status/recheck plus clear content access, a printable/downloadable receipt and purchase-linked support; invoice wording must match the document actually issued |
| Supporter inbox — `/inbox/` | New index over existing chats | P1 | All creator conversations, unread state and a route back to purchased messages; existing delivery/draft/history behavior remains useful |
| Following — `/following/` | New | P2 | Free, persistent creator follows and a chronological feed of public work; show paid teasers only where the creator has explicitly published them |
| Notifications and preferences — `/notifications/` | New | P2 | New member posts, replies and optional expiry reminders; read state, per-creator controls and email preferences |
| Saved posts — `/saved/` | New | P2 | Private bookmarks linked to the supporter identity; saving never grants paid access |
| Publishing studio — existing post dashboard/editor | Improve | P1 | Draft/published states, autosave, audience choice, separate public teaser, full member preview, media upload progress and recovery |
| Creator sales — `/creator/dashboard/sales/` | New detail workflow over existing earnings | P1 | Searchable product/membership/message sales, payment/refund state, fee breakdown and order details with a support reference |
| Verification and payouts — existing settings/payout screens | Improve | P0 | Distinct identity and bank states, reason for rejection, next action, available/pending/held amounts and payout progress |
| Help and support — `/help/`, `/support/` | New | P0 | Getting started, membership/access/payment help, a ticket form tied to the relevant purchase and a way to check the response |
| Terms, privacy, refunds and community rules | New public pages | P0 | Accurate purchase/access terms, creator obligations, data handling, refunds, copyright/reporting rules and contact details; link them at signup/checkout/footer |
| Operator workspace — staff-only support/report/payment queues | New workflow using existing admin where practical | P0 | Investigate and assign cases, inspect provider references, record decisions/reasons and track resolution without directly editing financial facts |

Do not create a separate page for every setting. Share navigation, order details and components between related screens. For example, the first receipt can extend purchase status, and the first operator queue can live in Django admin.

## Improvements that matter most for this audience

### 1. Make the membership worth joining

The profile must quickly answer: “What work does this creator make?”, “What extra content do members receive?”, “How often is it published?” and “What will this cost me?”

- Let creators feature a few public samples and a main membership offer.
- Add a short membership pitch and specific, deliverable benefits: process videos, early releases, behind-the-scenes posts, downloadable work or a member archive.
- Add optional creator-set publishing expectations. Do not invent activity, testimonials, follower counts or popularity badges.
- Use a mobile join action that stays easy to reach without hiding content or controls.
- Give each post and tier its own link and public sharing preview for Instagram bios, YouTube descriptions and messages.
- Store public teasers/samples separately from paid bodies and attachments. A blurred paid image in public HTML is not a safe preview.

**Done when:** a new visitor can understand an offer and open the correct checkout from a direct link, with no need to search through profile tabs.

### 2. Make publishing dependable

- Add saved drafts and autosave before scheduling. Refreshing or a failed upload should not lose work.
- Add explicit public teaser versus member-content fields and a preview for each audience.
- Add galleries/multiple images, upload progress, media replacement and accessible captions/alt text.
- Generate thumbnails for discovery. Verify real mobile video playback and seeking; direct file serving alone does not establish good streaming behavior.
- Add scheduling after a reliable background worker and retry/visibility mechanisms exist. Define timezone behavior and publish only once.
- Add pinned posts and simple collections/series so members can find past work.
- Keep rich text constrained and sanitized if introduced. Existing plain text should remain valid.
- Show exactly which tiers can open a post. Current access is tied to a specific tier; higher prices do not automatically include lower-tier posts. Decide cumulative versus separate tiers before advertising that behavior.

**Done when:** a creator can draft, preview, publish and revise a member post on mobile, and only the selected audience receives its protected content.

### 3. Give supporters a useful place to return

- Promote Library and Memberships into visible navigation instead of burying them under buyer settings.
- Put recent member content first, with creator filters and clear routes to older work.
- Group membership access by creator/tier and purchased downloads by item. Keep each transaction available in payment history without repeating library cards.
- Show access start/end dates and renewal clearly. Manual renewal remains available; optional prepaid-wallet deductions require explicit consent and stop on insufficient funds or an increased price above that consent. Card/UPI checkout does not create automatic billing.
- Distinguish “end remaining access now” from future subscription cancellation; the existing action ends access and does not issue a refund.
- Add receipts, a welcome/access email and optional expiry reminders through an idempotent delivery queue.
- Add persistent free follows separately from the existing free 30-day membership. A follow should not expire or imply paid access.
- Establish what happens to existing members when a creator closes their account, stops publishing or removes promised work; connect the chosen remedy to support.

**Done when:** a buyer can return after signing in on another device, find the purchase/content, understand expiry, renew intentionally and obtain help.

### 4. Make earnings and expectations transparent

- Show a price-to-take-home estimate in tier/product editors using the actual fee rules.
- Explain captured earnings, provider-reconciled funds, available balance, reserved payouts and money already paid out separately.
- Confirm who bears gateway charges and who issues receipts/tax invoices before publishing the pricing page. Keep creator net earnings and platform net revenue distinct.
- Distinguish each fixed 30-day access purchase from optional wallet renewal and from future provider mandates. Show the selected renewal state and cancellation effect.
- Correct “paid members” reporting to exclude free members. Current analytics pass the general active-member count into some paid-member labels.
- Keep current membership value separate from revenue actually earned and from any future recurring-revenue metric.
- For paid messages, state the price and what is purchased. Decide response expectations and the unresolved-message support path before actively promoting it.

**Done when:** a creator can trace a sale through fees to their balance and payout, and supporters understand precisely what they bought.

### 5. Improve navigation and visual consistency

Use the Explore page's visual language across profiles, membership details, member home and checkout. Create shared form, button, status, empty-state and modal components rather than redesigning each page separately.

Suggested supporter navigation: **Explore · Library · Inbox · Account**, with Following added when implemented. Show **Start creating** to visitors and a clear **Creator studio** switch to creators. Creator navigation should prioritize **Overview · Posts · Memberships · Audience · Sales · Payouts · Settings**.

Check desktop/mobile layouts, keyboard navigation, form errors, loading/retry states and long titles. Display payment states with distinct wording and appropriate colors; the current payment-history table uses the same green styling for different statuses.

## Delivery sequence

**15 November 2026 update:** creator/member view switching and member navigation are now implemented. Prioritise the returning-member Home/Library and Inbox portion of Batch B alongside creator drafts/autosave. `MEMBER_EXPERIENCE_PLAN.md` defines the member pages, account boundaries, delivery order and acceptance criteria; the remaining features there are planned.

| Batch | Focus | Deliverables | Acceptance gate |
|---|---|---|---|
| A | Offer and access | Profile improvements, individual post and membership pages, public teasers, clear 30-day copy, direct sharing links, basic funnel events | Public → locked → joined → expired viewers each see the correct content and next action; a purchase returns to the intended post |
| B | Publishing and member experience | Drafts/autosave, media/gallery foundations, member home, grouped memberships/downloads, supporter inbox | Creator work survives interruption; a returning member can find new and older entitled content on desktop/mobile |
| C | Communication and retention | Durable email delivery, receipts, preferences, expiry reminders, free follow and new-post notifications; scheduling once worker is reliable | Delivery is retried safely without duplicate notifications; follows remain separate from entitlements; scheduled posts publish once |
| D | Growth after feedback | Categories, curated discovery, private saves, series/collections, meaningful analytics, share-source reporting; selected promotions later | Creators can see which public work and links lead to joins and renewals; improvements are guided by pilot evidence |

**Parallel launch track:** finish staging/CI, SMTP/provider acceptance, payment/payout recovery, support/reporting, public policies and operating procedures. A and B can be tested with sample data before this track finishes; accepting real payments must wait for the P0 gates.

The first useful implementation slice is **Batch A**, starting with post and membership detail pages. It directly connects the new Explore page to the purpose of the business. Add the small fee/policy/support surfaces alongside it; do not wait until a buyer has a problem to build a contact path.

## Paid-beta gates carried forward from Phase 2

1. Observe remote CI and an actual PostgreSQL/HTTPS staging deployment; verify database and upload restoration and a workable rollback procedure.
2. Verify account activation/recovery and purchase emails using an authorized real mail setup.
3. Match sandbox capture, pending payment, callback loss, refund/dispute and payout/reversal cases to provider records. Every confirmed purchase must grant the right access without duplicate charging.
4. Review the five historical positive unconfirmed transactions noted in Phase 2 against actual provider evidence; preserve their history.
5. Operate bounded reconciliation/cleanup jobs with overlap protection, failure reporting and visible last-run status. Keep payout execution explicitly controlled.
6. Provide a purchase-linked support route and a report/block path for creator content and messages, with a staffed review queue and recorded decisions.
7. Publish the selected policies for refunds, creator closure, membership expiry, paid-message expectations and uploaded content; implement the promised behavior.
8. Verify access boundaries for new post pages, teasers, notifications, feeds and media. Test draft/private leaks, refunds/expiry, creator closure and logged-out direct links.

This plan authorizes no live provider operations, invitations or scheduled jobs; those remain implementation/release activities.

## Measurement and pilot

Use a small opt-in pilot of roughly 3–5 artists/content creators, each with real public samples and a credible member-content plan. This is a proposed cohort, not an existing recruited group. Observe them publishing and a small group of supporters joining, finding content and renewing.

Instrument the first sales pages rather than waiting for a later analytics redesign. Exclude test orders, free joins and creator self-preview activity from paid conversion metrics; preserve privacy and do not put email addresses or protected post content into analytics events.

| Metric | Definition and decision it supports |
|---|---|
| Creators earning each week | Creators with at least one confirmed paid purchase during the week, with refunds reported separately; primary business outcome |
| Time to first paid member | Time from creator activation to first captured paid membership; shows onboarding and offer effectiveness |
| Membership conversion | Unique attributable membership-page visits that lead to a captured paid join; report the chosen attribution window and source |
| Access success | Confirmed buyers who can open the purchased content; missing access is an incident, not an ordinary growth trade-off |
| Member return | Paying members who return to view eligible content within 7 and 30 days; indicates whether the membership remains useful |
| Renewal rate | Memberships renewed within an agreed window around expiry, divided by those eligible to renew; keep fixed-term renewal separate from automatic subscription churn |
| Creator net earnings | Captured earnings after the defined platform fee and refund adjustments; not total checkout volume |
| Payout reliability | Time from eligible request to confirmed payout, plus outstanding exceptions |
| Support burden | Payment/access/message incidents per 100 confirmed purchases and time to resolution |

Set growth targets after collecting a baseline. Before launch, the hard requirements are correct access, no duplicate charges and a recoverable payment/payout process. Assess at least one full 30-day membership cycle before drawing conclusions about renewal.

## Defer until the core journey works

- Card/UPI recurring mandates: future work requiring provider mandates, cancellation, renewal failure/retry, notices and entitlement rules together. Site-only prepaid wallet renewal is already implemented with consent and stop rules; live funding and production scheduler acceptance remain pending.
- One-off paid posts: potential additional income stream, but require a new purchase/access model and should not delay memberships.
- Tips, bundles, coupons and referrals: introduce one at a time when creators identify a concrete sales need.
- Comments and community discussions: useful later if members want them; require moderation and notification handling.
- Algorithmic recommendations, infinite-scroll optimization, native apps and live streaming: defer until traffic, content volume or observed demand justifies their operating cost.
- Courses, appointment booking and unrelated seller tools: outside the chosen initial audience and product focus.

## Decisions to settle during the first design pass

- Whether higher tiers include lower-tier posts, and how membership upgrades should work.
- Whether members receive the full past archive while active, and what access remains after expiry.
- The creator's published release expectations and remedies for creator closure/non-delivery.
- Commission presentation, gateway-fee responsibility and receipt/invoice issuer.
- Which 3–5 creators and content formats will represent the pilot.

These decisions can be prepared with proposed defaults during design. They should be explicit before checkout promises or entitlement behavior depend on them.

## Source map

- `apps/accounts/views.py`, profile/Explore/buyer templates: discovery, protected profile rendering and supporter area.
- `apps/content/models.py`, `forms.py`, `views.py`: current one-attachment post model and immediate publishing flow.
- `apps/products/models.py`, `urls.py`: tier/product capabilities and absence of public offer-detail routes.
- `apps/payments/purchases.py`, `services.py`: purchase recovery and current commission behavior.
- `apps/analytics/services.py` and audience/analytics templates: financial metrics and remaining labeling inconsistencies.
- `apps/chat/views.py`: existing creator inbox, per-creator supporter conversations, unread/history behavior.
- `apps/common/views.py`: entitlement-aware media delivery.
- `PHASE_2_PROGRESS.md`, `PHASE_2_PLAN.md`: recorded integration evidence and outstanding launch gates.

This is a planning deliverable. No application behavior was changed during this review, and no new test run or external acceptance is claimed.
