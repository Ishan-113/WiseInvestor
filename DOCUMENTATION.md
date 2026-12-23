# WiseInvestor Development Documentation

This is the shared development log for **Ishan** and **Mayank**. The [README](README.md) is the guide to the project and local setup; this file records what changed, when it landed, and how it was checked.

- **Merged baseline:** through 22 December 2026 (IST), at [`278123a`](https://github.com/Ishan-113/WiseInvestor/commit/278123a). The baseline combines both contributors' work. Dates come from Git and the dated README notes; earlier entries are deliberately not assigned to either contributor without a reliable record.
- **Daily log:** starting 22 December 2026, record new work under its date and under Ishan or Mayank. Record joint work once under **Shared**. The first entry references the same cutoff rather than duplicating the baseline.

## Merged baseline

| Date (IST) | What landed |
| --- | --- |
| 28-30 Nov 2026 | Established the repository, Django backend and Flutter frontend. Added organizations, tenant-scoped broker filters, Flutter authentication, investor dashboard, shared themes, responsive navigation and reusable UI components. (`e04ecb5`, `786ef40`, `946ecca`, `22d769c`) |
| 1-4 Dec 2026 | Added investor trading and recommendation workflows, organization-scoped password recovery, permission-based admin navigation, analyst workspaces and public analyst directories. Integrated research administration and corrected published recommendation visibility. (`88502c1`, `51a1df4`, `a14b5dd`, `c800cb2`, `5553fcb`, `2053e39`) |
| 5-8 Dec 2026 | Unified portal theming, role-based sidebars and the analyst workbench. Refined mobile execution layouts, strategy legs, instrument-based lot/share conversion, estimated strategy value and investor navigation. (`01de5dd`, `eee4aa4`, `a1c0f87`, `f110b8e`, `1e4d04f`, `afc4224`) |
| 9 Dec 2026 | Added organization selection to login and connected the public Information Hub to that organization. Added organization-managed pages, FAQs, announcements and risk disclosures. (`5da2862`, `b5943a4`) |
| 10-11 Dec 2026 | Expanded multi-broker wiring and organization isolation, enforced share units for equity and 24-hour IST windows, and added per-user Zerodha Kite credentials, callback and account sync. (`8d61ea0`, `a21f7dc`) |
| 15-18 Dec 2026 | Added broker adapters and workspaces, improved SMTP/OTP error handling, and expanded Zerodha and Dhan quote/order adapter support. Centralized the brand palette, simplified broker setup and loading of order legs, and added verified assigned-IP routing for guarded Zerodha orders. (`a93e4fb`, `3d04705`, `a77b9f3`, `b2eb939`, `20c73e7`, `a61cab0`, `09469a4`, `39fda12`) |
| 19 Dec 2026 | Imported Kite instrument metadata and NSE derivatives, made analyst quotes available locally, hardened mapping and order preflight, surfaced rejection reasons, added hosted broker scaffolding and guarded after-market order handling, and improved dashboard/order-review UI. (`7b0d024`, `7e81660`, `7b7ef60`, `504fed0`, `8ae917c`, `7808b3f`, `80dc814`) |
| 20 Dec 2026 | Integrated V55 scanning, journals, paper recommendations and manual investor paper fills. Added guarded automatic publication of paper signals and a separate per-organization recommendation auto-publish toggle. Improved responsive authoring/recommendation screens, tenant permissions and paper data validation. Guarded local Dhan equity orders and made analyst price lookup on demand instead of storing LTP in the instrument master. (`b8dc3dd`, `2b50449`, `eb5d6b9`, `ce9b646`, `c5a0861`) |
| 21 Dec 2026 | Added independent V55 subscriber settlement, partial exits, cost estimates and four virtual wallets. Improved instrument/category validation, quote retry/staleness, portfolio refresh, Zerodha order confirmation and mock exit checks. Simplified the then-existing Market catalog to metadata only. Added scanner diagnostics, graphite/teal Django styling, broker-specific setup guides/local pilots, investor profile fixes and order-review polish. (`016db8e`, `5159997`, `6e8ac91`, `70c7cb3`, `0c3aa63`, `33b476c`, `4204949`) |
| 22 Dec 2026 | Moved V55 into **Strategies** for both analysts and investors; the investor paper feed now loads there, not on Recommendations. Moved the local analyst/V55 Kite connection controls to **Super Admin** while retaining on-demand analyst quotes. Removed Market and Watchlist from the investor UI and their dashboard requests; existing backend records were not deleted. Restored the subtler graphite/teal glass treatment and kept Portfolio at the top. (`278123a`) |

### What the merged baseline supports

- **Investor:** organization-aware registration/login and OTP; portfolio, broker connections, recommendations, Strategies (paper trading), My Trades, account/profile and Help & Support. Booking a paper fill is separate from submitting a broker order.
- **Research Analyst:** organization-scoped authoring, multi-leg recommendations, review/publish, history, import, workbench and V55 Strategies. The analyst can request a quote for a selected instrument, but does not manage the platform's local Kite quote session.
- **Organization Admin:** manages the organization's members, analysts, public information and publishing settings. Recommendation visibility and entitlements are enforced separately from publishing and execution. Live payment checkout is not implemented.
- **Super Admin / Django Admin:** platform administration and instrument reference data. Local analyst Kite setup lives at `/superadmin/kite-connect/`. This is separate from an investor's Zerodha broker connection. One configured instrument API key does not provide independent simultaneous Kite authorizations for several organizations.
- **V55 paper trading:** entry window 09:30-09:40 IST. The four virtual wallets (INR 20,000, 1 lakh, 3 lakh and 5 lakh) size independently under a 0.5% risk budget and a three-entry daily limit per wallet. Subscriber monitoring and settlement are tracked separately from the strategy position. This does not place live orders.

### Verification and handoff limits

- Historical reports are not full-suite checks of the current commit. See the [20 Dec bug log](docs/bug-log-2026-12-20.md) and [21 Dec review](LOCAL_REVIEW_2026-12-21.md). On 22 Dec, focused Django and Flutter checks covered V55 access, navigation and the paper feed; the broader mocked order-error test still needs review.
- The instrument preflight failure documented on 19 Dec was fixed and tested with a mocked mapping failure; that was not proof of a live fill. Historical database repairs were local, not shared changes.
- Use mock broker tests by default. Passing connection, routing or preview tests does not establish live broker readiness. The mock MIS/CNC exit checks do not provide automatic protection for live entries. Check the [broker setup comparison](docs/brokers/BROKER_SETUP_COMPARISON.md) for broker-specific limits.
- Pulling Git synchronizes code and documentation, not `.env`, credentials, broker sessions, enabled organization pilots, SQLite data or local V55 journals. Use the [local handoff](docs/brokers/LOCAL_DEV_HANDOFF.md) for setup, migrations and smoke checks. Back up an existing local database before migrations.

## Daily log

### 23 December 2026 (IST)

#### Ishan

- Separated the organization Research Analysts list from general member management. The new analyst-only creation form assigns default role permissions automatically and rejects existing memberships and non-analyst roles. Existing member management and permissions remain available. Verified 35 organization/workflow tests plus the final 5 focused authorization tests; no migrations or live account changes.

- Unified Super Admin and Django Admin creation: the organization code auto-generates when blank, and admin email and initial password are required on create. Existing passwords are never overwritten. Successful organization deletion now also removes exclusive ordinary member accounts that have no other membership or retained history; shared, platform and protected identities are preserved.

- Added the public For Organizations landing page and private Super Admin Organization Enquiries inbox. Validated public write-only intake with rate limiting, no automatic tenant creation, and Super Admin-only review and status updates. Migration 0011 creates the enquiry table; local enquiry records must not be shared in Git.

- Renamed the shared organization Static IP navigation, added the separate Flutter landing page and reference-style footer, and replaced the public guest dashboard entry with verified-account registration. The old guest URL now uses the normal login gate.
- Added the Free signup tier (organization membership migration 0010). Free is not eligible for static IP reservation or requests; the organization portal excludes Free from manual assignment. Free investors can select Silver, Gold or Platinum in the existing no-charge development tier picker. Billing and paid entitlements remain separate; choosing Free does not silently release an existing reserved IP. Existing selections are preserved.


- **Platform information management:** Both public landing pages share one responsive footer. Footer information links explicitly load existing published global records (organization is NULL), independently of the selected tenant. Super Admin > Information Pages reuses the tenant editors for all 11 pages, FAQs, announcements, and risk disclosures with a strict platform-admin guard. Tenant-specific content and drafts remain isolated. No new database tables or migration are needed.
- **Organization landing refinements:** Replaced the demo CTA with Make an enquiry; six feature cards align in equal-height responsive rows (three, two, or one column). The work email remains the applicant contact saved in the private Super Admin Enquiries inbox; submitting does not send email or create an organization.

- Verified new-org creation and sign-in with a missing ORG_ADMIN group through both admin paths. Any local data repair or SQLite backup stays local.

#### Mayank

- **Broker setup:** Matched the Zerodha return page to the app's teal theme. Back to WiseInvestor focuses the original tab where possible and attempts to close only the callback tab, with a manual fallback. No extra tab is opened. Reconnecting the same authorized Zerodha identity can reuse a removed account within the same user and organization; active and cross-organization links remain blocked. Historical order records are retained.
- **Strategies UI:** Organized the analyst scanner and investor views for desktop and small screens. Collapsing V55 no longer moves the page to the center. Added compact prices, watchlist and scanner evidence, distinct simulation labeling, a historical equity curve and an outcome breakdown. The curve comes from 690 archived trades from the original SMA9 simulation; Kite did not reproduce it. Do not present it as live performance or as validation of the current scanner.
- **Human-reviewed V55 entries:** A fresh, non-duplicate signal can become an analyst draft with a share ceiling, then go through existing approval and publishing. An eligible investor can open the same order review used for Recommendations. Only the investor's confirmation submits one regular NSE MIS buy limit. Reviews expire, reject cross-workspace or unsupported orders, and block duplicate submissions. No live strategy automation or attached exits.
- **Sizing:** The confirmation reads the selected Kite account's available equity cash (capped at net equity funds less collateral), applies 0.5% planned risk, reserves a modeled 0.20% entry-value buffer, floors to whole shares, and caps size by cash and the approved ceiling. Refreshes or rejects an expired or unsafe sizing review; never increases the confirmed quantity. Deposits and virtual wallets stay separate.
- **Exit alerts:** Investor Strategies reads Kite fills and the remaining NSE MIS net position while the page is open. It flags the stop, target or a completed 15-minute close below SMA9 when the required data is available. Unverified prices and mixed positions do not generate signals. Alerts do not submit, amend, or cancel orders and are not a protective stop, an attached target, or a background phone notification.
- **Local handoff:** Keep your database, broker sessions, environment and Kite credentials local. A local development database on the prior baseline should already have organizations migration 0009; back it up before applying any pending migrations. The organization-scoped Kite market-data login in Super Admin is separate from the investor's trading account. Renew the morning data login after 06:00 IST before the 09:15-09:30 scanner start window, and keep Django running. Approval and investor confirmation must occur while the signal is still fresh.
- **Verification:** Use broker fixtures for sizing, stale reviews, chart and exit alerts. No live order, real fill, or live exit was tested.


### 22 December 2026 (IST)

#### Shared

- Established the merged baseline above at `278123a`. New work goes in this daily log.

#### Ishan

- Started this shared documentation and linked it from the README.
- **Merged:** Audited WiseInvestor screens and workflows. Strategies stays accessible when the portfolio dashboard request fails; late recommendation responses no longer replace the current detail; V55 retains the last known paper fills during refresh failures. The recommendation API enforces instrument/category matching, and local Super Admin makes the Kite session scope explicit and blocks reconnect during active paper monitoring. Verified with offline regression tests; no live orders or broker sign-ins.
- **Merged:** Switched native Django Admin display and input to IST while retaining UTC storage, and explained the required Organization Code. Simplified investor navigation, moved non-Kite broker setup into full pages with numbered steps and aligned copy fields, fixed internal Mock authorization, and added confirmed removal of disconnected broker links without deleting order history. Verified with 56 Flutter tests and 31 Django tests. No live orders or broker logins.
- **Merged:** Used the possessive workspace title and replaced the Zerodha-first onboarding action with one Connect Broker button that scrolls to the full broker catalog.
- **Merged:** Matched the non-Kite broker setup layout to Zerodha's numbered cards. Each provider's instructions, inputs and actions now live in their own step. Dhan and hosted OAuth unlock verification once sign-in is ready; Mock remains simulation-only, and unconfigured Upstox remains a setup preview.

- **Merged:** Extended V55 paper automation with guarded local auto-start, the Analyst Review Queue, read-only previews, and an isolated ₹20,000 replay. See [V55 paper setup](docs/v55-paper-automation.md).

- **Merged:** Added optional V55 hosted review in Zerodha Kite for individually reviewed fresh signals. The account holder submits in Kite; paper entries, exits and wallets are unchanged. No stop or target order is attached. Verified with mocked broker access.
- **In this changeset:** Made registration retries recoverable for the same unverified email and eligible organization. Retries respect the OTP resend cooldown and do not create a second account or membership. Investor sign-in now checks the password first, then requires the emailed code for that sign-in challenge; email-only OTP sign-in is no longer available.
- **In this changeset:** Added a guest preview that uses the real investor dashboard layout with clearly labeled demo data and no account or live broker session. The dashboard's empty broker state now says **Connect Broker** rather than selecting Zerodha for the investor.
- **In this changeset:** Added tinted Silver, Gold and Platinum placeholders. Eligible investors choose a tier after verifying registration; signing back in resumes an unfinished choice. The app stores and displays the choice per organization membership. Migrations `0007_signup_plan` and `0008_existing_investor_signup_plans` add storage and mark qualifying existing investors without a tier or active subscription for selection. Staff and investors with an existing active subscription are not included in the backfill. The choice is not a checkout, a charge or a paid entitlement.
- **In this changeset:** When an eligible investor chooses a tier, WiseInvestor reserves an active, unused static IP from that organization's inventory if possible. Existing eligible investors are backfilled by migration `0009_static_ip_requests` without replacing existing assignments. If no IP was assigned, Account offers an idempotent request. Authorized organization admins see pending requests at the top of the organization dashboard and the IP inventory; the alert clears when an IP is assigned. The investor sees only the public IP, not proxy configuration. Assignment does not register or verify the IP with the broker, provide routing credentials, or place orders.
- **Verification:** Focused Django checks cover allocation, exhausted inventory, organization isolation and the org portal request-to-assignment flow. Focused Flutter tests cover the plan picker, subscription display, Account IP status and requests (including an organization change during a request). Back up the local development database before applying migrations; do not copy another developer's database, credentials or broker sessions.


#### Mayank

- **Merged** (`336a158`): Added organization-scoped, read-only Upstox registered-IP checks and the callback URL to setup metadata without exposing app credentials. Added investor setup guidance for Upstox, Angel One and Shoonya; checks do not place orders or prove live routing. Updated broker setup docs and tests.
  Verified: Django `apps.brokers.tests_hosted_login` (7 passed); Flutter `production_broker_integration_test.dart` (21 passed).

## How to add an update

Add the latest date at the top of **Daily log**. Under your own name, write what changed, how it was verified and what remains open. Link the commit or PR when available. Use **Shared** once for joint work. Mark unmerged work **Local only** or **In review**; update it to **Merged** once it lands. Do not put credentials or customer data in the log.

~~~markdown
### DD Month YYYY (IST)

#### Ishan

- [Merged / In review / Local only] What changed and why. Commit or PR: ...
  Verified: ... | Follow-up: ...

#### Mayank

- [Merged / In review / Local only] What changed and why. Commit or PR: ...
  Verified: ... | Follow-up: ...
~~~
