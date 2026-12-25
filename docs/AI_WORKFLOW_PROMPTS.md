# Mayank's high-value AI workflows

Saved 25 December 2026. The point is useful verified work, not token count, unrestricted privileges, or a promise of unlimited/free usage. Use the smallest sufficient context and available free tools; where a task naturally divides into independent work, ask for narrow parallel read/review lanes and one coordinator/writer. Do not ask for extra agents solely to burn compute. Work against the current repository and actual local changes; never assume an agent or external service is free merely because a reel says so.

## 1. Build or repair a feature (end-to-end)

```text
Work in my current WiseInvestor checkout. Goal: [specific user-visible outcome]. Read the applicable handoff/docs and current diff; preserve unrelated local work. Define acceptance criteria, risk boundaries and non-goals before changing code. Use relevant installed skills; delegate genuinely independent areas (e.g. backend, Flutter frontend, fixture QA) when useful and keep one integration owner. Reproduce the issue or baseline first, implement the smallest complete fix, verify allowed and denied actions, review actual diff independently, fix findings, and run the full isolated release gate. Check desktop/mobile and tenant/account state where relevant. Report exact changes, before/after evidence, actual tests/skips, limitations, and update DOCUMENTATION.md under MayankGupta2310. No paid tools, private data transfer, real orders, destructive changes, deployment or GitHub push without my explicit approval.
```

## 2. Performance optimization (measured, not speculative)

```text
Optimize [specific slow route/page/job] in the current WiseInvestor code. First profile on a representative fixed synthetic fixture and identify the main bottleneck (query counts, CPU, latency, bytes, memory or I/O). Freeze workload, environment and output, run at least three comparable measurements and report medians. Test one optimization at a time; retain only changes with measured benefit and exact output/strategy parity. Preserve tenant isolation, logs, risk checks and error paths. Separate mock/local measurements from production claims. Use a focused independent reviewer, run relevant regressions and full isolated gate, save benchmark artifacts and Mayank documentation. No paid tools, live orders, private data export or push/deploy without approval. If further speedups are noise or riskier than benefit, stop and explain.
```

## 3. Security, reliability and meaningful testing

```text
Audit [specific subsystem] in WiseInvestor for a real failure mode, without contacting live brokers/payments. Map actor, tenant, resource, state and intended permissions; test both authorized and forbidden behavior, especially late responses, duplicate submissions, empty/missing data, stale sessions and limits where relevant. Use synthetic fixture-only data; check backend enforcement rather than just hiding controls. Where useful compare against an independent reference model and use bounded in-memory mutation tests to demonstrate that a specific broken guard is detected; never modify production guard logic for the experiment. Audit our own built client for plaintext secret/private markers and report only redacted findings. Independent reviewer must inspect actual diff; fix material issues, rerun targeted and full release checks, document verified evidence and uncertainties. No live credentials, orders, installs, external tracking or remote push/deployment without approval.
```

## 4. Strategy research (protect production V55)

```text
Research [strategy hypothesis] as an isolated research-only candidate. Freeze exact production V55, the selected benchmark, date calendar, symbol universe, capital/risk and order model. Replay all models on the same valid data, with verified actual broker charges, adverse slippage assumptions, 0.5% risk, whole shares and the existing daily cap. Test one causal factor at a time before combinations; use older chronological development and later validation/forward data, never hindsight or fabricated fills. Report yearwise P&L, traded days, frequency, fees, win/loss, drawdown, unresolved trades and dataset coverage; reject cherry-picked or overfit changes. Check independent parity and retain benchmark/source evidence only in private local research. Do not enable live strategies, submit orders, publish signals or alter production rules without distinct explicit authorization. Free authorized data only; no purchase or push of private journals/results.
```

## 5. Sales and organic marketing (save, don't post)

```text
Use our AiNexTech content playbook and approved original synthetic demo of [one product capability]. Create three distinct strong opening hooks, pick one and state why, draft a 20–45 second educational reel, captions, own B-roll/overlay plan and one clear CTA to an approved demo or enquiry. Use actual verified fixture results only; no promises, fabricated testimonials, private broker/account data or trade recommendations. Design a paired four-week content experiment with same-age 24h/7d metrics, follows/reach, watch-time heuristic, and qualified opt-in enquiries. Make a short optional requested reply, not auto-DM or unsolicited follow-ups; do not post or contact anyone without approval. Ask the responsible company reviewer about applicable disclosures and identity before using any securities-content draft. Use existing free tools; preserve draft in CONTENT_EXPERIMENTS.md with source/licence and reviewer checklist.
```

## 6. Editing real, owned footage (after providing a clip)

```text
Inspect my attached original recording. Provide an edit decision list with actual source/timeline times, suggested safe pause/filler cuts and best-take selections that preserve meaning. Make a reviewed transcript, remap caption timing after cuts, use high-contrast safe-margin captions, original or authorized B-roll with attribution/rights, and restrained transitions. Protect account identifiers, credentials, IPs, personal information, private trades and customer data. Do not copy music from reels; voice-only unless an allowed original soundtrack is requested. Compare the time/correction count against a manual baseline only if it is measured. Produce a local preview and checklist for human review, no posting, external processing, paid service or installation without approval. If no audio/transcript is accessible, report exactly what can be verified, don't invent captions.
```

## 7. Reel research / ongoing idea queue

```text
Review this reel: [URL]. Extract actual visible evidence, accessible captions and cited primary sources. Distinguish creator anecdotes from verified data, and compare to WiseInvestor's current local diff and existing safeguards. If useful, use narrowly scoped independent source/review agents; queue implementation one stable candidate at a time rather than rushing. Implement only measurable safe improvements, benchmark equal workloads or run appropriate tests, review independently, record limitations and outcomes in REEL_RESEARCH_LOG.md and DOCUMENTATION.md under MayankGupta2310. Save useful marketing/editing ideas separately in CONTENT_EXPERIMENTS.md. A no-change decision is valid. No paid services, live orders, unreviewed pushes/deployment or external posting without approval. If inaccessible, say which source steps failed rather than guessing.
```

## Reproducible local commands (Windows)

- Read the current staged evidence: `Backend/.venv/Scripts/python.exe tools/release_gate.py status`.
- Exercise the optional bounded mutation pilot: `Backend/.venv/Scripts/python.exe tools/verify_entry_limit_mutations.py` (isolated synthetic DB only).
- Scan our own compiled Flutter artifact: `Backend/.venv/Scripts/python.exe tools/audit_web_bundle.py <actual gate attempt web-build directory>` (limited signature test, not proof of security). Keep logs and raw private inputs local.
- For exact release workflow see [RELEASE_WORKFLOW.md](RELEASE_WORKFLOW.md). A passing gate does not convey GitHub push, live trading, messaging or production deployment permission.
