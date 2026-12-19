# Upstox and Angel One login

**Goal:** Connect both remaining catalog brokers using their official login, before portfolio and orders.

**Design:** Keep one Connect Broker UI and reuse its authenticated callback and encrypted account persistence. Broker redirects land on separate configured callback paths that replace provider credentials with a short-lived, encrypted server-side receipt bound to the existing one-time user/broker/org state. Fixed provider hosts, allowlisted HTTPS callbacks, no provider credentials in Flutter, and no portfolio or order capabilities in this phase. Keep activation explicit until operator configuration and browser verification.

- [ ] Add mocked callback/API tests in Backend/apps/brokers/tests_hosted_login.py: code or token -> receipt -> existing authenticated account API; state replay, wrong user/organization, secret redaction, and unsupported operations.
- [ ] Implement the two adapters in integrations/brokers/hosted_login.py, using only the documented authentication/profile endpoints; register in factory.py.
- [ ] Add encrypted, state-bound handoff in apps/brokers, and fixed provider callback paths; reuse the existing relay with only allowed fields.
- [ ] Document configuration and explicit activation; run focused broker tests and Django check.
- [ ] After phase 1, implement read-only holdings/positions/funds as a separate change; order placement last, with mock validation before any live configuration.
