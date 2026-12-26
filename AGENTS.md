# WiseInvestor engineering workflow

For any code change, preserve existing user edits and local configuration. Start with the latest checkpoint and relevant diff. Before editing, read only applicable sections of `README.md`, `DOCUMENTATION.md` and the backend/frontend handoff. Follow `.agents/workflows/wiseinvestor-release.md` and `docs/RELEASE_WORKFLOW.md` for the full builder-to-reviewer release process.

- Define a bounded change and acceptance criteria. Assign disjoint builder scopes; keep local data and credentials private.
- Independent reviewers must inspect the actual diff, not only a builder summary. A builder cannot self-certify their work. Fix material findings and re-review the new candidate.
- Performance changes require equal-workload before/after measurements and parity; strategy changes require an offline matched replay. Never skip validations or tests to make benchmarks faster.
- Run isolated full backend and frontend regressions and the local web build. Use the release gate to bind evidence to the current snapshot. The gate is evidence tracking, not a security sandbox or authorization grant.
- Do not change a strategy's behavior, tenant access, live order/payment safeguards, delete user records, expose credentials, commit/push/deploy or perform live transactions unless specifically authorized. Do not enable research-only strategies for investors without separate authorization. A ready gate is a request for human review, not permission to publish.
- Update datewise `DOCUMENTATION.md` with the actual contributor, changes, findings, tests and limitations. For Mayank's work use MayankGupta2310.

## Economical execution

- Keep one manager and one writer per file. Delegate only independent work or review. No recursive delegation. When selectable, prefer economical models for routine work and Astra for difficult reasoning.
- Recover existing outputs first. Trace affected callers and tests with targeted searches. Load only relevant skills. Summarize results and preserve raw logs, private evidence and checkpoints outside tracked source.
- Before costly steps, save one small checkpoint outside the repo. From the project root in PowerShell run
  `$record = python tools/checkpoint.py --tests "counts and settings" --evidence "local path" --failures "none or details" --next "next command"` then `if ($LASTEXITCODE -eq 0) { $record | Set-Content -Encoding utf8 $checkpoint }`
  with $checkpoint set to a private file outside the repo. Check the exit code and keep secrets out of notes.
- Resume with `python tools/checkpoint.py --check $checkpoint` and `git status --short`. Reconcile drift before continuing. Reuse evidence only for identical source, settings and dependencies. Confirm gate status separately.
- Turn recurring errors into deterministic checks with allowed and denied synthetic fixtures. Run focused tests first. Serialize Flutter compilation and run the full gate on the final reviewed candidate. Prefer existing scripts and completion events. Avoid polling and unnecessary background jobs.
