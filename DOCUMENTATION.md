# WiseInvestor Development Documentation

Shared datewise development log for **Ishan** and **Mayank** (IST).
See [README](README.md) for setup. The [detailed log before compression](https://github.com/Ishan-113/WiseInvestor/blob/ffdd490cbc9372dc9909e152f7443c9d6a2ff3bb/DOCUMENTATION.md) retains original evidence, commands, test checkpoints and historical notes.

## Merged baseline

| Date (IST) | What landed | Commits |
| --- | --- | --- |
| 28–30 Nov | Django/Flutter foundation; organizations, auth, broker filters, dashboard and responsive UI. | `e04ecb5`, `786ef40`, `946ecca`, `22d769c` |
| 1–4 Dec | Investor trades and recommendations; tenant password recovery, analyst/admin workspaces and publishing permissions. | `88502c1`, `51a1df4`, `a14b5dd`, `c800cb2`, `5553fcb`, `2053e39` |
| 5–8 Dec | Unified themes and navigation; mobile execution, multi-leg strategies and lot/share calculations. | `01de5dd`, `eee4aa4`, `a1c0f87`, `f110b8e`, `1e4d04f`, `afc4224` |
| 9 Dec | Organization-aware login and Information Hub: managed pages, FAQs, announcements and risk disclosures. | `5da2862`, `b5943a4` |
| 10–11 Dec | Multi-broker isolation, equity share units, IST windows and per-user Kite login/sync. | `8d61ea0`, `a21f7dc` |
| 15–18 Dec | Broker adapters, SMTP/OTP handling, Zerodha/Dhan quotes and orders, shared palette and guarded assigned-IP routing. | `a93e4fb`, `3d04705`, `a77b9f3`, `b2eb939`, `20c73e7`, `a61cab0`, `09469a4`, `39fda12` |
| 19 Dec | NSE instrument import; analyst quotes, order preflight/rejection fixes, hosted brokers and guarded AMO handling. | `7b0d024`, `7e81660`, `7b7ef60`, `504fed0`, `8ae917c`, `7808b3e`, `80dc814` |
| 20 Dec | V55 scanner, simulation journals/fills and publishing; responsive analyst UI, validation, guarded Dhan orders and on-demand quotes. | `b8dc3dd`, `2b50449`, `eb5d6b9`, `ce9b646`, `c5a0861` |
| 21 Dec | V55 wallets, settlements, partial exits and costs; quote freshness, broker pilots/setup, order review and frontend polish. | `016db8e`, `5159997`, `6e8ac91`, `70c7cb3`, `0c3aa63`, `33b476c`, `4204949` |
| 22 Dec | V55 moved to Strategies; Kite market-data setup moved to Super Admin; Market/Watchlist hidden without deleting records; broker setup/IP checks. | `278123a`, `336a158` |
| 23 Dec | Institutional/tenant portals, Free plan, enquiry inbox, compiled web preview, V55 analyst review/MIS sizing, kill switches and scoped Shoonya/AliceBlue pilots. | `ebb0d3e` |
| 24 Dec | Tenant-isolated accounts, paid tiers/Razorpay scaffolding, Options Radar research desk, ₹1L daily cap, paid broker-first onboarding and strategy retake. | `a83110b`, `43d0200`, `85ba8d2`, `765002d`, `ffdd490` |
| 25–26 Dec | V55 Hybrid research, RA Kite connect, matched historical reports, named strategy catalog, broker readiness labels, performance/security hardening, clean-install validation and serial release gate. | `027ac43`, `57ba1c1` |
| 27 Dec | Milestone 4 splash/page load measurements, RA Strategy Desk directory/labels, simplified Hybrid UI, investor Hybrid daily performance/cards and live-provenance guards. | `d385c4a` |
| 28 Dec | Shoonya/broker route readiness and manual portal fallback (Ishan); concurrent V55/Hybrid scanning, Windows journal/opening recovery, centralized company Kite data, unified Hybrid desk, 2027 NSE calendar, portability fixes and manual Kite-session status patch (Mayank). | `8be9151`, `d5ec03c`, `d63eca8`, `d337148` |

The merged baseline ends on **28 December 2026 (IST)**. Earlier detailed entries are preserved in the [pre-compression log](https://github.com/Ishan-113/WiseInvestor/blob/ffdd490cbc9372dc9909e152f7443c9d6a2ff3bb/DOCUMENTATION.md).

## Daily log

Add the latest IST date below as short bullets under **Ishan**, **Mayank** or **Shared**.

## Current handoff and outstanding work

- Keep local `.env`, SQLite, credentials, sessions, private data and V55 journals outside Git. Use your own authorized broker/data accounts; back up before migrations. [Local handoff](docs/brokers/LOCAL_DEV_HANDOFF.md).
- Use current [release QA checklist](docs/RELEASE_QA_2026-12-24.md) for deployment, HTTPS, OTP, worker, backup and callback checks. No public DEBUG or dummy QA deployment.
- Razorpay merchant onboarding, public signed HTTPS webhooks and real settlement verification remain pending. Demo checkout is not a real payment; recurring billing/refunds are separate.
- V55 market-data login is separate from trading: renew after 06:00 IST before weekday scan 09:15–09:30; review before 09:40. Deploy supervised production workers with proper calendar/data rights and durable journals before promising live scans. Paper simulation and approved user-confirmed broker review are distinct; no automatic live exits.
- Broker/catalog readiness, verified assigned IP, broker authorization and actual fills are different milestones. Use approved provider onboarding; never bypass restrictions or enable trading merely with a catalog flag. Radar stays research-only/disabled.
- Earlier logs and fixture test results are historical, not verification of the current checkout. See [20 Dec bug log](docs/bug-log-2026-12-20.md), [21 Dec review](LOCAL_REVIEW_2026-12-21.md) and [broker comparison](docs/brokers/BROKER_SETUP_COMPARISON.md).

## How to add an update

Add the latest IST date at the top of **Daily log**, then short bullets under **Ishan**, **Mayank** or **Shared**. Record changes, commit, verification and outstanding work; link detailed reports instead of copying them. Mark local/unmerged work clearly. Never include private data or credentials.
