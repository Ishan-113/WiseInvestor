---
name: wiseinvestor-release
description: Local builder, independent reviewer, benchmark, regression and human approval gate for WiseInvestor
---

Read `docs/RELEASE_WORKFLOW.md`. Capture the actual candidate with `tools/release_gate.py snapshot`. Use independent reviewers for each required domain, record failed findings, send them to the builder for repair, and re-review the new snapshot. Record verified benchmark evidence, run isolated full checks and inspect `status`. Never publish or push based on a gate status alone. Preserve local-only credentials, database, journals, broker tokens and private strategy research. No live orders or charges during tests.
