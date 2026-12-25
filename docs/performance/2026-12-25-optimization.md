# WiseInvestor performance audit - 25 December 2026 (IST)

MayankGupta2310 | Local working tree based on ffdd490. No GitHub push, deployment, credentials, real payments, broker orders or trading-rule changes.

## Measured results

Three-run medians, same fixture and local machine; comparisons are per workload/stage, not an overall site-wide speedup. Timing varies with the parallel jobs and local disk scheduling; query/read counts and exact output parity are the stronger evidence. The dashboard mock uses fixed transport latency, not live network or browser timings. The log-redaction stress workload is intentionally pathological; do not extrapolate it to normal requests. The developer check fold uses test-only hashing; production password hashing is unchanged.

| Workload | Fixture | Before runs | After runs | Median before | Median after | Speedup | Evidence |
|---|---|---:|---:|---:|---:|---:|---|
| Org analyst analytics | 100 analysts | 2374.23 / 1005.64 / 1135.28 ms | 32.36 / 47.04 / 29.78 ms | 1135.28 ms | 32.36 ms | 35.09x | 401 to 3 queries; exact fixture payload |
| Public analyst directory | 18 cards | 282.87 / 421.33 / 433.27 ms | 125.38 / 78.78 / 136.53 ms | 421.33 ms | 125.38 ms | 3.36x | 36 to 2 queries; tenant-pair keys |
| Recommendations feed | 10 premium cards | 28.42 / 29.15 / 26.97 ms | 17.06 / 18.34 / 17.89 ms | 28.42 ms | 17.89 ms | 1.59x | 14 to 5 total queries; one entitlement query |
| RA comparison data fetch | 739 stored simulated trades | 26.22 / 19.91 / 27.35 ms | 4.50 / 3.95 / 4.23 ms | 26.22 ms | 4.23 ms | 6.20x | One query both; skip 322,826-byte ledger when only summary needed |
| Daily report export | 690 trades / 520 days | 2.265 / 1.639 / 1.739 s | 0.790 / 0.646 / 0.702 s | 1.739 s | 0.702 s | 2.48x | 1,560 to 520 daily reads; 2 to 1 mock DB snapshots; exact summary |
| Daily metrics computation | 520 archive days | 0.144 / 0.180 / 0.179 s | 0.061 / 0.073 / 0.063 s | 0.179 s | 0.063 s | 2.85x | Same daily metrics, no discarded curves/buckets |
| Flutter dashboard bootstrap | 40 ms mock transport | 172.00 / 104.00 / 103.00 ms | 109.00 / 68.00 / 56.00 ms | 104.00 ms | 68.00 ms | 1.53x | 11 to 9 HTTP requests; not network or browser production latency |
| Log sanitizer | 500 synthetic ordinary lines | 171.54 / 101.49 / 124.20 ms | 76.83 / 78.89 / 17.33 ms | 124.20 ms | 76.83 ms | 1.62x | Ordinary synthetic log fixture; exact non-sensitive output parity |
| Log sanitizer stress | 4 synthetic long diagnostics | 6229.38 / 2625.14 / 2637.70 ms | 6.30 / 7.38 / 6.79 ms | 2637.70 ms | 6.79 ms | 388.41x | Pathological input, not app speed |
| V55 Kite replay | 952 archived stock-day snapshots | 0.257 / 0.354 / 0.272 s | 0.170 / 0.162 / 0.174 s | 0.272 s | 0.170 s | 1.60x | Exact ordered output SHA-256 parity |
| V55 broad replay | 2,372 archived stock-day snapshots | 0.879 / 1.158 / 1.059 s | 0.509 / 0.618 / 0.915 s | 1.059 s | 0.618 s | 1.71x | Exact ordered output SHA-256 parity |
| Hybrid compression prep | 3,104 archived stock-day snapshots | 3.786 / 3.873 / 3.680 s | 2.876 / 3.009 / 2.496 s | 3.786 s | 2.876 s | 1.32x | Exact ordered output SHA-256 parity |
| Weighted component prep | 3,104 archived stock-day snapshots | 3.495 / 4.081 / 7.015 s | 3.029 / 2.971 / 4.765 s | 4.081 s | 3.029 s | 1.35x | Exact ordered output SHA-256 parity |
| Combined developer check pipeline | system check + migration drift + 2 fixture tests | 71.688 / 39.002 / 27.163 s | 58.940 / 38.722 / 24.947 s | 39.002 s | 38.722 s | 1.01x | Same checks; shared laptop timing noisy; no tests skipped |

## Memory and disk I/O

- Report-only query Python traced peak: 1,177,348 to 115,893 bytes (90.2% reduction). This is one workload, not a whole-application memory-leak audit.
- Log benchmark traced peak 6,697 bytes before and after, no retained fixture allocation. Inline bearer/basic credential redaction also corrected; no actual credentials tested.
- Forward export logical reads: 3,461,703 to 1,153,901 bytes (66.7% reduction); file validation, reconciliation, atomic fsync and replacement remain.
- Compact generated JSON across 520 days: 1,150,781 to 846,929 UTF-8 bytes (-26.4%). Actual 20-file atomic runs wrote 51,077 vs 36,121 bytes each, with identical parsed content and 20 fsync/replace operations each. Atomic-write wall times were highly variable; no reliable speedup claim. Existing archives are not rewritten en masse; savings apply as reports are exported. Logical bytes are not physical SSD writes.

## Profiling

- Original report export cProfile identified `read_days` three times and 1,560 file opens; single validated snapshot reduces opens to 520. Stage benchmark before daily-metric and compact JSON changes.
- Scanner cProfile: 1,089,608 valid-bar checks accounted for about 86% of compression prep; SMA9 mean was about 77% of the original V55 replay. Replaced generator/slice allocation and used exact integer-ratio float mean with stdlib fallback.
- All 3,104 Kite and 3,915 broad cached snapshots had identical outputs after scanner changes, with 100,000 exact randomized mean cases and numeric type/corner-case verification. Broad compression/weighted single-run observations were not included in median rankings.
- Log cProfile: regex substitutions dominated the stress case; bounded token starts plus marker check avoid repeated rescans.

## Reproduction

- Local benchmark harnesses: `.tmp/benchmark-scanner.py`, `.tmp/benchmark-scanner.json`, `Backend/.tmp/benchmark_reporting.py`, `Backend/.tmp/reporting-benchmark/` (raw timings, cProfile reports and sampled stack flame graphs), `.tmp/backend-org-perf-harness.py`, `.tmp/backend-org-perf-legacy.py`. Raw private research files remain local, not tracked.
- Developer checks: `cd Backend; .venv\Scripts\python.exe check_all.py`. The same system check, migration drift check and test discovery run in one isolated process. Ordinary `manage.py test` defaults to isolated settings; explicit settings still override. Never run production with test settings.
- Frontend: `flutter test --no-pub`; dashboard mock benchmark covered actual repository bootstrap pathways and authentication/tenant sharing boundaries.

## Validation status

Focused regression tests passed across the reporting, scanner, middleware, backend and frontend lanes. Final combined suite and release results:

- Full isolated Django verification: 518 tests run, 517 passed, 1 skipped, zero failures/errors; system and migration drift checks passed. Two additional focused tests passed after final JSON whitespace change.
- Exact frozen Hybrid parity: all six capital/universe scenarios, net P&L/trade counts/days/drawdown and every trade key matched the original report. Broad 100k still 203,750.22 over 739 trades and 578 traded days.

- Full Flutter suite: 410 passed, 30 opt-in visual capture tests skipped, zero failures. Release web build succeeded in 87.5 seconds. Local optimized frontend deep link and Django backend both returned HTTP 200. Preview launched with automated execution and automatic scanning disabled; no deployment. Main JS size 3,896,317 bytes versus previous preview 3,894,643 bytes (+0.043%); runtime/request improvements, not a claim of smaller frontend bundles.

## Independent-review follow-up

Re-run of the controlled dashboard repository mock after the refresh scope guard: before 172/104/103 ms (median 104), after 80/47/45 ms (median 47), 11 to 9 requests persisted (different laptop load; not a live-site claim). The subsequent mutation-scope repair preserves the independent initial request coalescing. All six exact frozen research summaries revalidated read-only after stronger import checks; source-reported stress summary has no stress ledger. No changed trading model outcomes. See independent review findings in `docs/RELEASE_REVIEW_2026-12-25.md`.
