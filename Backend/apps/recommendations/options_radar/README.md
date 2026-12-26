# Options Radar (version radar-selling-1)

Independent of V55. Research-only, disabled by default. No Kite adapter, broker
session, order submission, auto-exit, credentials, or background execution is
imported from the supplied archive. V55 remains unchanged.

## Inputs and operation

Use a timestamped normalized snapshot from an authorized option-chain provider.
There is no licensed live provider configured or polling worker enabled. Do not
scrape NSE or reuse the standalone archive's private credentials. The ingestion
interface is intentionally offline/explicit. One JSON object per symbol/expiry:
- symbol (NIFTY initially), observed_at (ISO 8601 with offset), expiry (YYYY-MM-DD),
  spot and verified contract lot_size
- daily_closes: completed previous daily closes, oldest to newest (at least 50);
  intraday_open and intraday_closes: at least six consecutive records with positive
  close and timezone-aware completed_at. Use exact five-minute close boundaries
  from 09:20 IST onward in the current session, ending at the latest completed
  boundary at observed_at. Missing bars are never filled or interpolated.
- monthly_expiry (YYYY-MM-DD, strictly later than expiry), monthly_atm_iv (positive)
- chain: rows with strike, CE and PE, each carrying
  contract (exact provider instrument identifier), bid, ask, iv, oi, oi_change,
  and observed_at. Only valid, positive two-sided prices with OI and no more
  than 15% relative spread can construct a leg. No stale LTP fallback.
- snapshot clock, selected-leg quotes and candidate times must be within 90 s;
  provider must ensure OI and date-level bar provenance, valid instrument master,
  exchange holiday calendar and authorization for storage/display.

Offline one-snapshot preview (never database mutation):
```
python manage.py replay_options_radar snapshot.json --source "Offline fixture" --settings=config.settings.dev
```
With a strategy deliberately enabled by an administrator *after* licensed data
and replay validation, the same ingestion command's --persist --organization
<slug> flags record a live-clock snapshot; no broker is contacted. The strategy
stores a SHA-256 digest of the normalized input, result, factors, chosen legs
and rejection reason, scoped to organization, symbol, version and observation
time. Duplicate timestamps are idempotent. Two consecutive distinct matching
regime/strategy/expiry scans 120–360 s apart are required to become a candidate.
Analyst or authorized organization admin can review and publish only a fresh,
confirmed candidate. Published research rows expire 90 s from observation;
they never carry a live recommendation/order ID.

The original directional scoring is retained (PCR, OI walls, EMA20/50, RSI,
prior close momentum), with EMA/RSI discounted on sideways price action.
Neutral confidence was corrected to 25 points each for low directional score,
sideways behavior, rich IV and price inside OI walls. Volatile conditions have
zero selling confidence; no credit setup on low IV, IV event spike or expiry day.
Confidence is a rule-agreement score, not probability of winning. The four
eligible selling structures (bull put, bear call, iron condor, iron butterfly)
have paired same-expiry hedges. Strike spacing follows original ATM straddle
move and 0.75% offset, constrained to actual liquid strikes. Modeled expiry EV
uses original lognormal integration, directional tilt and ~1% leg-premium cost;
POP is approximate and uncalibrated. **Neither predicts actual intraday returns.**
Threshold defaults: confidence 45%, modeled edge 0.02, no more than a research
candidate; 09:30–14:30 entry window and six completed five-minute bars. Profit
target/loss alert modeled as 50% max profit/loss, not submitted orders.

## Integration

- Apply migration recommendations 0007 after verified DB backup.
- configure_options_radar --organization <slug> --member-id <membership ID> is
  dry-run by default; --apply creates disabled definition and explicit assignment.
- Organization admin / RA desk: /o/<slug>/workspace/strategies/. Admin assigns
  members, RA/admin reviews only same-org records. Open the strategy cards to
  enter each workspace; the Options Radar review is at /o/<slug>/workspace/strategies/?strategy=options-radar.
  Existing V55 access is
  grandfathered unchanged. New models can have multiple assignments per member.
- Investor API: GET /api/v1/recommendations/strategy-signals/ authenticated and
  organization scoped; only assigned published fresh signals. No execution route.
- Investor Strategies overview displays assigned strategy statuses; Signals
  displays whole research spread with expiry, legs, estimated maximum P&L and
  confidence. Until licensed data and approval, no signals appear. No ROI,
  equity curve or backtest metrics invented.
- sizing.lots_for_review rejects missing verified funds/margin, applies the
  risk budget to whole lots, checks both initial and final basket margin and
  charges. Not wired to actual broker account yet. Exact basket margin,
  live quote read, suitability/permissions, user-submitted order review,
  partial-fill risk, reconciliation and independent results remain gates.
- Archive had 442 NIFTY scans (6 days), 95 net-credit candidates, no selling
  entries. 3 logged trades were bull call spreads, including a live test.
  The archive has no reconstructable historical chain series: no valid
  historical options-selling backtest yet. Provider and fixture tests do not
  constitute live execution or profitable results.
