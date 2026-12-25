# WiseInvestor engineering workflow

For any code change, preserve existing user edits and local configuration. Read `README.md`, `DOCUMENTATION.md`, and the relevant backend/frontend handoff before editing. Follow `.agents/workflows/wiseinvestor-release.md` and `docs/RELEASE_WORKFLOW.md` for the full builder-to-reviewer release process.

- Define a bounded change and acceptance criteria. Assign disjoint builder scopes; keep local data and credentials private.
- Independent reviewers must inspect the actual diff, not only a builder summary. A builder cannot self-certify their work. Fix material findings and re-review the new candidate.
- Performance changes require equal-workload before/after measurements and parity; strategy changes require an offline matched replay. Never skip validations or tests to make benchmarks faster.
- Run isolated full backend and frontend regressions and the local web build. Use the release gate to bind evidence to the current snapshot. The gate is evidence tracking, not a security sandbox or authorization grant.
- Do not change a strategy's behavior, tenant access, live order/payment safeguards, delete user records, expose credentials, commit/push/deploy or perform live transactions unless specifically authorized. Do not enable research-only strategies for investors without separate authorization. A ready gate is a request for human review, not permission to publish.
- Update datewise `DOCUMENTATION.md` with the actual contributor, changes, findings, tests and limitations. For Mayank's work use MayankGupta2310.
