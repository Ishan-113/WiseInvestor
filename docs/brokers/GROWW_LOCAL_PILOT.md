# Local Groww personal pilot

Use Groww's official Trading API. Generate a short-lived Access Token in the Groww portal, then enter the account's UCC and token in Connected Brokers. WiseInvestor verifies the UCC using Groww's profile endpoint before saving the encrypted token. No broker password, API secret or TOTP seed is needed. Reconnect with a fresh token after expiry (6:00 a.m. IST).

From Backend, run `python manage.py configure_groww_personal_catalog --organization <slug> --settings=config.settings.dev` to preview. Add `--apply` to enable the connection form for the named local organization. The integration accepts connections only from localhost and cannot submit orders.

Use Sync Portfolio after connecting. Funds, holdings and positions use Groww's private account APIs. Holdings are matched by exact ISIN and symbol against the local equity master; valuations require the linked account's quote access. If a listing or value cannot be verified, the sync fails rather than writing guessed prices or clearing the old snapshot. This is not a shared market data feed.

A real order flow is a separate step: confirm Groww permits the target use case, verify a real pilot account, reconcile provider instrument mappings, and use the account's verified Groww-whitelisted static route. No live orders were sent during development.