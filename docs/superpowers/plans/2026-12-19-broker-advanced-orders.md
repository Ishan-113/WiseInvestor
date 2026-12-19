# Broker-native AMO and GTT

AMO means immediate user-authorized submission to a broker's expressly queued
order path, not executing when the exchange is closed. A trigger is a separate
long-lived conditional instruction, not a filled trade or a synthetic scheduler
job.

| Broker | AMO | Trigger |
| --- | --- | --- |
| Zerodha | Kite order variety `amo`, which is explicit | Kite GTT triggers |
| Dhan | Explicit AMO in DhanHQ SDK; verify order source and native security ID before enabling | Forever Order |
| Upstox | V3 derives session on its side and ignores the flag; do not describe it as queue-only | GTT v3 |
| Angel One | SmartAPI infers AMO after close; do not describe it as queue-only | GTT Rules |
| Shoonya | Retail UI advertises AMO; vendor REST PlaceOrder docs do not specify an AMO field | PlaceGTTOrder |

1. Start with an explicit AMO request for a single Zerodha delivery limit order.
   Persist order intent before dispatch; reconcile and cancel with the correct
   broker variety. Keep regular requests unchanged. Claim dispatch once even
   when the worker or transport fails. Do not use an automatic regular fallback.
2. Expose only account-eligible capabilities and confirm in Order Review. Verify
   queued vs filled, failed vs unknown and manual cancellation with mocks.
3. Add Dhan only with broker-native mapping, exact assigned egress and no
   default security ID. Do not send a queue-only intent via APIs that silently
   downgrade it to a live regular order. Provider-hosted flows can be evaluated.
4. Implement a separate trigger record/API keyed by tenant, account and broker
   trigger ID. Validate threshold, limit price, product, instrument, session,
   expiry and permissions; model armed, rejected, cancelled, expired, triggered
   and linked order separately. Never treat a trigger ID as an order ID.
5. Verify all adapters with no-network mocks; no catalog permissions changes,
   live submissions, production rollout or credentials in tests.
