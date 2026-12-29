# WiseInvestor comprehensive performance audit - 26 December 2026 (IST)

MayankGupta2310 | exact input snapshot HEAD 027ac43b6e6b4713350c71d3a1aabee99669b135, 65 existing local changes, release-gate fingerprint 121d09fa431247b987084f071e61cb638130f028af0d5ce53171079da10ba551. All 1,064 non-ignored source paths were frozen and independently hash-checked locally before changes. No actual credential/session, customer database, real broker/market-data request, payment, order, public signal, deployment, or GitHub push. No migrations or index changes.

## Measured backend candidates

Scope: isolated Django test settings and in-memory fixture DB with same source, data, auth/tenant context and response fields. Each comparison is workload-specific, not a whole-site speedup; small sample p95 values use nearest rank and are not production SLAs. Tests and benchmarks did not use real users or external services. Separate-process timings below are affected by shared laptop CPU, browser rendering and OS scheduling; output hashes, query counts and allocation evidence are more robust than absolute timing gains.

| Workload | Baseline/candidate median ms | Baseline/candidate p95 ms | Reduction | Queries | Evidence |
|---|---:|---:|---:|---:|---|
| Portfolio totals, 1,600 synthetic holdings/positions/strategy rows | 208.3 → 67.0 | 354.3 → 90.6 | 67.8% | 6 → 6 | Exact projected values, same Python Decimal accumulation; traced peak 6,472,075 → 131,591 bytes |
| Analytics totals, same fixture | 247.5 → 53.3 | 393.8 → 85.2 | 78.5% | 6 → 6 | Traced peak 6,470,901 → 131,099 bytes |
| Reports, 1,600 synthetic outcomes | 102.6 → 32.4 | 182.0 → 65.7 | 68.4% | 4 → 4 | Traced peak 4,991,367 → 125,911 bytes |
| Organization member workspace, 3,040 synthetic audit logs | 194.9 → 216.5 | 373.3 → 367.7 | no timing improvement | 3 → 3 | Traced peak 16,838,139 → 357,277 bytes; minimal projected audit fields and streaming latest record |
| Dashboard status JSON | 13.7 → 14.5 | 24.5 → 17.8 | no median gain | 10 → 8 | Same fields, avoid unrelated counts on JSON path |
| /auth/me one pending membership | 45.97 → 9.67 | 272.92 → 12.30 | timing noisy; no causal % | 8 → 5 | Exact 774-byte response hash |
| /auth/me twenty pending memberships | 193.54 → 10.83 | 808.96 → 17.35 | timing noisy; no causal % | 46 → 5 | Exact 7,220-byte response hash |
| Exact-slug public landing (unchanged control) | 7.02 → 2.94 | 17.56 → 3.86 | unchanged code | 1 → 1 | Exact 222-byte response; timing control demonstrates shared-host variation |
| Isolated fresh-process Django system check, warm OS file cache, five alternating paired runs | 4,116.8 → 3,790.8 | 7,302.1 → 5,714.1 | 7.9% | n/a | Identical exit, stdout and stderr SHA-256; lazy Excel dependency |


Initial one-shot cold API observations (ms, before → after), recorded separately from nine warm baseline/candidate samples for totals: portfolio 2,445→1,650 (312B each, 7 queries); analytics 466→46 (312B, 6 queries); report 225→71 (376B, 4 queries); dashboard status 81→87 (545B, 10→8 queries); member workspace 279→260 (17,855B, 3 queries). Membership cold sample one pending 830→69ms, twenty 179→11ms, unchanged public slug 17→4ms. These are single cold observations under variable load; not robust speedup estimates. Auth/landing warm p50/p95 use 25 samples and body hashes match exactly.
Portfolio/report payload comparisons retain actual data, monetary precision, ordering, tenant scopes and response fields. The benchmark excluded only generated timestamps where needed to compare deterministically. Allocation measurements are tracemalloc Python peaks, not whole-process RSS. The startup import profile indicated openpyxl 1.73s cumulative under contention, via recommendations/services.py when registering URL routes, despite Excel being used only on explicit XLSX import. Import lazily only for XLSX, close read-only workbook after parsing or errors, retain existing package dependency, CSV BOM/Excel headers/blank and all-zero row semantics. Do not claim startup interpreter memory from the Windows venv launcher sampling.

The membership query optimization reuses the existing usable-broker predicate, includes the same user and tenant, active/expiry/provider/approval flags, distinguishes legacy/pending/completed and preserves exact order. It annotates request-local state rather than caching across requests; no authorization, OTP, session, market or execution policy change.

## Scanner / background timing

Repeated nine alternating paired runs on synthetic 12-stock, 60-session V55 opening-history fixture; exact ordered output/decision hashes across frozen V55, Weighted/Hybrid and unchanged Options control. Optimized Python OHLCV aggregation only; native index getters preserve original iteration and min/max/sum order, including Decimal, NaN and signed-zero edge checks. No altered rule, target, stop, eligibility, timing, cutoff, data throttling, risk or provider behavior. No live scanner claim.

| Synthetic workload | CPU median ms | CPU p95 ms | Wall median ms | Wall p95 ms |
|---|---:|---:|---:|---:|
| V55 | 111.33 → 80.08 (-28.1%) | 123.05 → 101.56 | 163.49 → 143.95 (-11.9%) | 327.55 → 317.32 |
| Weighted/Hybrid | 91.80 → 85.94 | raw evidence | 204.19 → 229.92 (no wall gain) | raw evidence |
| Options control (unchanged) | no claim | no claim | 9.79 → 9.25 (noise) | raw evidence |

V55 Python traced peak 46,553 → 46,329 bytes. Preservation verified on synthetic complete decision fixtures; no fresh real historical provider replay in this audit. Existing archived reports and live-data readiness restrictions retained.

## Actual browser baseline

Exact previously validated release artifact (all 47 files, 43,721,332 bytes, main.dart.js 3,937,300 bytes, hash 9408cf242b5fd84f54e892514d308bd0d78db473813566876c05ed1ec617720f). Fresh headless Chrome profile, 1440×900, SwiftShader software rendering, isolated local fixture and browser interception of hardcoded API to separate ports. No external HTTP, real tenant data, real broker connection, payment, order or paper fill. Action-to-visible includes automation/routing/rendering, not production TTFB. Cold disables and clears HTTP cache; warm same-process revalidation. Small n nearest-rank p95 is effectively worst observed.

| Scenario | n | Visible p50 / p95 ms | Median request count | Median encoded bytes |
|---|---:|---:|---:|---:|
| Landing cold | 5 | 6,639 / 10,992 | 14 (2 API) | 9,711,199 |
| Landing warm | 5 | 5,327 / 5,641 | 12 (1 API) | 2,535 |
| Strategies non-expanded | 7 | 921 / 3,905 | 2 | 2,431 |
| Signals | 7 | 841 / 1,343 | 3 | 2,980 |
| Dashboard return | 7 | 516 / 531 | 0 | 0 |

31/31 target-label observations, 168 browser HTTP completions, zero external HTTP and blocked writes. Browser round-trip p50/p95: organization GET 104/262 ms; paper GET 314/749 ms (full feed and exit alerts distinct); strategy-signals GET 343/3,116 ms, includes fixture/interception and shared scheduling. Cold/warm initial document TTFB median 33.6/21.1 ms; JS heap medians cold 29.8 MiB, warm 52.1 MiB, Strategies 48.1, Signals 53.7, Dashboard 58.1 (not renderer/process RSS). Exact renderer WASM and main JS make up roughly 97% cold transfer; even warm 2.5 KB transfer leaves substantial Flutter/software-rendering initialization cost.

Offline gzip level 6 measured on exact static asset bytes: main JS 3,937,300→1,172,251 B, Chromium CanvasKit wasm 5,463,539→2,115,320 B, CanvasKit JS 86,270→27,694 B, bootstrap JS14,753→5,900B. This is a compression-size estimate, not actual hosted HTTP or time improvement. Recommend negotiated precompressed static hosting, appropriate versioned caching and verification of Content-Encoding in authorized staging; no deployment or serving/cache policy change. Do not delete alternate renderer variants, drop exit monitoring, disable onboarding/auth gates, or speculate on route splitting without behavior/compatibility tests. Existing lazy histories, pagination and zero-GET dashboard return remain intact.

## Coverage and remaining boundaries

Source inventory includes 19 Django app packages, 189 Flutter Dart source files and 99 HTML templates. Parallel lanes audited hot API/data paths, tenant startup, scanner and scheduled tasks, UI/client reads, actual browser and cross-scope safety. Every endpoint or component was not separately benchmarked; safe static review and full regression supplement representative timing. Explicit limits: already-known auth cross-tab and API portfolio repository dynamic tenant-key issues require dedicated atomic scope work; paginated admin user list can warrant later profile, but no speculative authorization/serializer refactor here. PostgreSQL/Redis production lock/load behavior, hosted CDN/compression and actual market/provider readiness unverified. Do not present isolated data as real P&L, production-readiness or guarantee of speed.

## Frontend measured candidate and validation

A controlled MockClient and real portfolio repository subclass reproduced six logical fetch invocations and six cache lookups after five broker notifications while the read was pending. The optimized widget issues one fetch and one cache lookup (83.3% fewer logical attempts), while observed HTTP traffic remains **3 GETs / 153 response bytes in both versions**. The deferred mock repository separately reproduced six reads before and one after. Do not claim network transfer or wall-clock improvement.

Four previously failing stale-read/identity cases reproduced on the baseline: selection A→B→A, repository replacement, same account ID in a different tenant, and mismatched cached identity. Candidate guards request generation, repository instances and selected account/tenant/client/mode/credential identity before painting, deduplicates only matching pending listener-triggered reads, retains explicit refresh, sync POST and new read, retry and error paths. No persisted caching, login/auth policy, or broker execution changes. The known separate underlying API repository dynamic tenant-cache/sync scope issue is not solved by this widget patch.

Baseline and candidate tests run serially on the laptop, in independent copies. Candidate 29/29 focused Flutter tests passed: 8 new deterministic regressions, 6 existing portfolio/holdings/positions/funds/layout tests, 15 existing dashboard request/session/mutation tests. No new external requests.

## Focused validation and review

Backend query lane 15/15 (5 new), auth membership lane 14/14 (4 new), scanner lane 43/43 (new deterministic numerical/decision parity), startup lane 5/5 (CSV/XLSX value parity, lazy import and closure/exception checks), frontend 29/29. These overlapping suites are separate focused executions, not additive unique full-regression counts. Independent reviewer checked exact file hashes, query/response parity, tenant and negative cases, numerical/strategy invariance, request generation and safety boundaries. Full integrated gate and build outcome are recorded separately by the local release gate against the final document-inclusive source fingerprint (inspect release gate status and exact attempt before any approval). No automatic commit, publication, broker execution or approval.

Changed source and targeted tests:
- Backend/apps/analytics/services.py and test_projection_performance.py; Backend/apps/reports/views.py; Backend/apps/organizations/portal_utils.py and org_portal_views.py.
- Backend/apps/accounts/serializers.py and test_me_membership_query.py; Backend/apps/recommendations/preferences.py.
- Backend/apps/recommendations/v55/rules.py and test_scanner_bar_parity.py.
- Backend/apps/recommendations/services.py and test_tabular_import_startup.py.
- Frontend/lib/apps/user/portfolio/widgets/broker_portfolio_workspace.dart and Frontend/test/user_app/portfolio_request_dedup_test.dart.
- This report and DOCUMENTATION.md only. Preserve all other earlier local changes.

Reproduce from the local audit evidence folder (AppData Local WiseInvestor performance/comprehensive-audit-2026-12-26-1112), including immutable baseline, per-file SHA manifest, candidate paths and raw fixture benchmark/test logs. Files outside the source roots, actual database/credentials/private research, and synthetic fixture session cookies never belong in Git or release handoff. Do not treat isolated fixture performance, prior local test counts, or compilation as evidence of hosted production readiness.


