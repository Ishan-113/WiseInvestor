# Hybrid cache validation handoff

`features.validate_symbol_cache(token, day, expected_sessions=..., listing_date=...)` now requires a verified, complete per-symbol session calendar spanning the EMA seed start through the prior session. Omit documented non-trading dates and use a verified listing date where applicable. The validator rejects missing daily dates, missing 5-minute sessions/bars, invalid OHLCV and fewer than 200 closes. Without a calendar it returns False.

The running prewarmer may have imported the old validator. Its `validated` count is provisional. Preserve that process and its cache; before resuming or certifying readiness, update the caller to supply the verified calendar and revalidate all mapped symbols. Do not infer a calendar from the cache itself. No verified calendar is bundled with this change.
