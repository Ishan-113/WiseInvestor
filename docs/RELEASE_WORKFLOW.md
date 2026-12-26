# WiseInvestor release review workflow

## The five gates

1. **Builder:** define goal, non-goals, baseline, affected code and acceptance tests. Keep changes local, do not overwrite unrelated edits, and split into distinct scopes when parallel work is useful.
2. **Independent review:** a reviewer who did not build the change inspects actual staged/unstaged/untracked code. Record concrete findings with severity, line, evidence and remedy. Backend, frontend, strategy and workflow/general scopes are required when their paths change. A failed or missing required review blocks the candidate. Fixes go back to a builder; a separate reviewer checks the repaired code. No builder self-review.
3. **Benchmark:** for performance, compare equivalent inputs and outputs with repeated measurements (at least three runs and median where feasible). For strategy changes, freeze parameters and verify an exact offline replay; show net, count, drawdown and trade identity. If irrelevant outside strategy scope, record why not applicable. The gate requires a passing replay/benchmark artifact for strategy-domain changes. Store a report and hash it. Do not use previous benchmark speedups to assert unrelated code got faster.
4. **Regression:** run the gate unit tests, full isolated Django checks/migration drift/tests, Flutter tests and a Flutter web release build using the localhost development target (compilation smoke test, not verified hosted production configuration). Django test settings skip local .env; gate subprocesses drop inherited app secrets and isolate default journal/report paths. Automated trading and scanning stay disabled. Adapter tests must use mocks/fixtures; this is not an operating-system network sandbox. Inspect skips and failures. Do not use a test database or test settings in production. No publishing, deployment or trading.
5. **Human review and explicit approval:** the coordinator shares the diff summary, independent review results, exact benchmark and actual test results with the user. A ready gate is **not** approval to commit, push, deploy, publish signals, or place trades. Only the user decides those separate actions.

## Local command flow

From the repository root on Windows (substitute the actual Flutter binary path if different):

```powershell
$py = '.\Backend\.venv\Scripts\python.exe'
$candidate = (& $py tools/release_gate.py snapshot | ConvertFrom-Json)
$fp = $candidate.fingerprint
# Only after genuine independent review, one per indicated domain:
& $py tools/release_gate.py review --snapshot $fp --scope backend --reviewer 'independent-backend-reviewer' --verdict pass --note 'Reviewed actual candidate; no unresolved material findings (reference to review)'
# Repeat per $candidate.required_reviews. Record fail when appropriate.
& $py tools/release_gate.py benchmark --snapshot $fp --verdict pass --artifact docs/performance/2026-12-25-optimization.md --note 'Same-workload measurements and exact output parity verified; see report'
# For non-performance tasks: --verdict not-applicable --note 'Specific reason'
& $py tools/release_gate.py checks --snapshot $fp --flutter 'C:\src\flutter\bin\flutter.bat'
& $py tools/release_gate.py status
```

On a memory-constrained machine, run the same full suites sequentially and limit Flutter test concurrency (for example, append `--serial --flutter-concurrency 1` to the `checks` command above). The default still runs Django and Flutter concurrently with Flutter's own default test concurrency. Both modes execute the full gate-unit, Django, Flutter, and, on success, web-build stages. Each attempt records the selected execution options in its evidence; no coverage or fingerprint requirement changes.

The gate fingerprints HEAD, staged and unstaged Git diffs and untracked nonignored files. Evidence and check/build logs live under ignored `.tmp/release-gate/<fingerprint>/`. A code or documentation change starts a new candidate and blocks stale review/benchmark/test attestations. Change notes and documentation before capturing the final candidate. The benchmark artifact, regression logs, and main web build entrypoints are hashed and rechecked by status. Each check attempt marks any prior pass as running/blocked before launching; separate logs/build folders and OS locks prevent stale artifacts and concurrent checks. If tests alter tracked files, inspect the diff and re-review; do not force a passing result. Sensitive candidate paths are rejected; do a separate review of content and handoff package for secrets as names alone cannot prove a repo is secret-free.

The gate is a transparent local evidence checker; reviewer identity and benchmark notes are attestations, not cryptographic identity verification. Real independent review is required. Never fabricate reviewer names, evidence, results or human approval. It cannot protect against someone with write access deliberately falsifying state, and it never automatically commits, pushes or deploys. No runtime app functionality or production policy is changed by this workflow.

Run workflow unit tests with `Backend/.venv/Scripts/python.exe -m unittest discover -s tools -p test_release_gate.py`.

## Own web-bundle privacy check

After the gate builds a localhost development release, run `Backend/.venv/Scripts/python.exe tools/audit_web_bundle.py <actual gate attempt web-build directory>`. Only scan our own compiled artifact (the directory must be inside this repository and contain index.html/main.dart.js). The scanner is read-only, reports relative files and rule counts, redacts signature-matching path names and never reveals matching text, checks private/back-end filenames and known plaintext credential/private research markers across all bundle bytes, rejects linked/oversized files, and returns nonzero if review is needed. This is a limited signature scan, not proof that no secret can exist, that all runtime requests are authorized, or that the local build is production-ready. Inspect findings privately and repeat against the exact intended deployment artifact, never competitor binaries. Gate unit discovery now includes all `tools/test_*.py` fixture tests; the actual bundle scan is an additional explicit local check. Run `tools/verify_entry_limit_mutations.py` for the optional fixture-only safety test sensitivity pilot.
