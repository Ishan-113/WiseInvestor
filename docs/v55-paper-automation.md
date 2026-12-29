# V55 paper automation

V55 scans NSE equities and simulates entries and exits. It publishes eligible paper calls without waiting for analyst review. The subscriber paper wallets are separate and remain opt-in. Nothing in the scanner, review queue, or replay submits an order to a broker.

## Local setup

1. Keep Django running on the same computer, explicitly bound to loopback. From PowerShell in `Backend`:
   ```powershell
   .\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000 --noreload --settings=config.settings.dev
   ```
2. In **Super Admin → Kite Connect**, authorize the market-data session for the exact organization. A personal broker connection, a shared legacy session, or another organization's session cannot start its automatic scan.
3. On an eligible trading day, Django checks every 30 seconds from **09:15 inclusive to 09:30 exclusive IST**. It selects the first active, verified analyst in that organization with recommendation-add permission. If there is no valid session or analyst by the cutoff, no automatic worker starts. **Strategies → Start paper scan now** is the manual fallback before 09:30; it does not bypass the daily guard.
4. Auto-start is a development-server feature. Set `V55_AUTO_SCAN_ENABLED=false` to disable the scheduler without removing the manual control. The built-in NSE cash-equity calendar uses the official [2026 holiday circular](https://nsearchives.nseindia.com/content/circulars/CMTR71775.pdf) and its [January 15 addition](https://nsearchives.nseindia.com/content/circulars/CMTR72260.pdf). Add separately verified closures with `V55_NSE_EXTRA_HOLIDAYS=YYYY-MM-DD,YYYY-MM-DD`. To opt in to later years, provide their official holiday dates and set `V55_NSE_CALENDAR_YEARS=2027` (example). Unknown years do not auto-start.
5. A durable per-organization/day start marker is shared with the manual path. A server restart cannot start a second worker. If the process stops mid-session, inspect the interrupted journal and worker logs. Do not delete the start marker to force a rerun.

## Analyst review and preview

Open **Strategies → Analyst review queue** from the researcher workspace or the analyst dashboard. Each symbol appears once, with its signal time in IST, paper quantity, stop, target, and measured breakout evidence. The queue flags delayed observations, repeated signals, and paper rows that lack supporting evidence. It does not stop eligible paper publication.

The read-only preview needs the same-day scanner journal, a running local worker, a fresh observed completed candle, and a unique, pending signal from the **09:30–09:40 IST** entry window. Both the latest journal timestamp and the signal candle close must be no more than 90 seconds old. The quantity comes from the strategy's paper allocation, not an actual account balance. No preview is generated from sample prices. The account holder must personally submit any live order in their broker account; there is no WiseInvestor live-submit control or background order dispatcher for V55.

## Recommendation lifecycle handoff

For each unique, fresh observation accepted by the same live review queue, the scanner creates one `DRAFT` Recommendation linked to that day's `PaperCall`. It uses the in-memory scanner snapshot because the scanner invokes its callback before writing that snapshot to disk. Repeated callbacks reuse the same recommendation code. Synthetic, stale, duplicate, or otherwise non-previewable observations do not create recommendation drafts.

Drafts belong to the analyst that started the worker and appear in that analyst's existing workspace under **Drafts**. The scanner never publishes them. The existing organization-controlled review/Save & Publish workflow remains the publication gate. After approval and publication, the same Recommendation appears in the standard investor Recommendations API and is linked from V55 Long in Investor Signals. The investor still reviews account-specific sizing and explicitly confirms any order; scanner and publication actions submit no broker order.

If a fresh observation cannot be converted because its NSE instrument is missing or its terms fail validation, Django logs a symbol-specific draft-block warning and continues the paper scan. The paper-call workflow is unchanged; a live recommendation is not exposed without a valid draft and approval.

### Optional Zerodha hosted review

Set `V55_KITE_PUBLISHER_API_KEY` locally to the public API key of a configured [Kite Publisher app](https://kite.trade/docs/connect/v3/basket/), then restart Django. Leave it unset for preview only. Do not use a secret, access token, or the instrument API credential. In **Strategies > V55**, open a fresh signal and choose **Review in Zerodha Kite**. WiseInvestor rechecks the same organization, user, signal, quantity and prices before opening the hosted review for one NSE MIS BUY limit. The account holder checks the Kite account, order and available funds and personally clicks submit in Kite. No stop or target is placed, and the handoff is not proof of an order or fill. Paper signals, exits and wallets are unchanged. No real order was used for verification.

## ₹20,000 replay

Strategies uses the latest completed journal in the same organization, or a clearly marked synthetic example if none exists. Replay resizes the selected paper trades from an independent ₹20,000 virtual balance, using recorded stops and exit rules. It processes events chronologically, applies estimated transaction costs, and does not reuse same-minute exit cash. It reports net P&L, ending balance, and skips for cash/risk limits or insufficient historical exit details. This is not a backtest of every signal and does not write to paper wallets or the next session's strategy balance.

## Offline verification

From `Backend`, with the project Python environment:

```powershell
.\.venv\Scripts\python.exe manage.py test apps.recommendations --settings=config.settings.test --noinput
```

The tests use synthetic prices and mocked outbound calls. They cover local start guards, tenant scoping, scanner evidence, replay cash, duplicate and stale previews, and rejection of live submission attempts. Tests may create paper records in the isolated test database, but must not produce a broker order or a trade execution record.
