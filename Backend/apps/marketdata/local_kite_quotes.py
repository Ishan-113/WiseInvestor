"""One local market-data login, independent of customer trading accounts."""
import json
import os
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from tempfile import NamedTemporaryFile
from zoneinfo import ZoneInfo

import requests
from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured
from django.utils import timezone
from django.utils.crypto import salted_hmac

from common.utilities import decrypt_secret, encrypt_secret
from .kite_read_limits import paced_read, read_status, record_read, scope_id

IST = ZoneInfo("Asia/Kolkata")
LOOPBACK = {"127.0.0.1", "::1"}
QUOTE_CACHE_SECONDS = 10
MAX_FRESH_TRADE_AGE = timedelta(minutes=2)


def local_session_path():
    path = getattr(settings, "KITE_LOCAL_QUOTE_SESSION_FILE", None)
    return Path(path) if settings.DEBUG and path else None


def company_org_id():
    return getattr(settings, "KITE_MARKET_DATA_ORG_ID", 0)


def save_local_kite_session(token, *, org_id=None):
    from apps.recommendations.scanner_journal import replace_with_retry
    owner = company_org_id()
    if owner and (owner <= 0 or owner != org_id):
        raise ValueError("Only Super Admin can refresh company data for the configured organization.")
    if not isinstance(token, str) or not token.strip():
        raise ValueError("Missing market-data authorization.")
    path = local_session_path()
    if path is None:
        raise ValueError("Kite quote sessions are local only.")
    now = timezone.now().astimezone(IST)
    cutoff = now.replace(hour=6, minute=0, second=0, microsecond=0)
    if cutoff <= now:
        cutoff += timedelta(days=1)
    payload = json.dumps({
        "token": token, "key": settings.INSTRUMENT_API_KEY,
        "expires": cutoff.isoformat(), "org_id": org_id, "company": bool(owner),
    })
    encrypted = encrypt_secret(payload)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with NamedTemporaryFile(mode="w", encoding="ascii", dir=path.parent, delete=False) as file:
            tmp = Path(file.name)
            file.write(encrypted)
            file.flush()
            os.fsync(file.fileno())
        replace_with_retry(tmp, path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def _session():
    path = local_session_path()
    key = settings.INSTRUMENT_API_KEY
    if path is None or not key:
        return None, None, "Instrument app unavailable"
    try:
        saved = json.loads(decrypt_secret(path.read_text(encoding="ascii"))) if path.exists() else {}
        if "org_id" in saved:
            scope = saved["org_id"]
        else:
            # Older versions wrote one file per organization for the same key.
            # Use only the newest locally saved login until the next successful reconnect.
            candidates = {
                candidate: int(candidate.stem[4:])
                for candidate in path.parent.glob("v55-*.session")
                if candidate.stem[4:].isascii() and candidate.stem[4:].isdigit()
            }
            if saved:
                candidates[path] = None
            selected = max(candidates, key=lambda candidate: candidate.stat().st_mtime_ns, default=None)
            if selected is None:
                return None, None, "Not connected"
            scope = candidates[selected]
            if selected != path:
                saved = json.loads(decrypt_secret(selected.read_text(encoding="ascii")))

        owner = company_org_id()
        if scope is not None and (type(scope) is not int or scope <= 0):
            raise ValueError("Invalid scope")
        if owner and (scope != owner or saved.get("company") is not True):
            return None, None, "Super Admin authorization required"
        if not owner and saved.get("company"):
            return None, None, "Company access disabled"
        if saved["key"] != key:
            return None, None, "Instrument app changed"
        expires = datetime.fromisoformat(saved["expires"])
        if expires.tzinfo is None:
            raise ValueError("Invalid expiry")
        if expires <= timezone.now():
            return None, expires.astimezone(IST), "Expired"
        token = saved["token"]
        if not isinstance(token, str) or not token.strip():
            raise ValueError("Invalid login")
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ImproperlyConfigured):
        return None, None, "Unable to read encrypted login"
    return (key, token, scope), expires.astimezone(IST), ("Company login saved" if owner else
            "Connected (org session)" if scope is not None else "Importer session only")


def active_local_kite_session() -> tuple[str, str, int | None] | None:
    return _session()[0]


def session_status(*, org_id=None):
    """Expose only safe metadata, without contacting Kite or disclosing other tenants."""
    auth, expires, label = _session()
    owner = company_org_id()
    if org_id is not None:
        if (owner and owner != org_id) or (auth and auth[2] != org_id):
            return {"label": "Unavailable for this organization"}
        if not owner and not auth:
            return {"label": "Company access disabled"}
    info = {"label": label, "expires": expires.strftime("%d %b %Y %H:%M IST") if expires else None}
    if auth and auth[2] is not None:
        info.update(read_status(scope_id(auth[2], auth[:2])))
    return info


def read_local_kite_session(*, org_id=None) -> tuple[str, str] | None:
    auth = active_local_kite_session()
    if auth is None:
        return None
    key, token, scope = auth
    return (key, token) if scope == org_id else None


def get_local_kite_quotes(request, instruments, *, org_id=None):
    """Fetch the last actual trades for visible instruments, fetching only cache misses."""
    if (
        local_session_path() is None
        or request.META.get("REMOTE_ADDR") not in LOOPBACK
        or any(h == "HTTP_FORWARDED" or h.startswith("HTTP_X_FORWARDED_") for h in request.META)
    ):
        return {}
    host = request.get_host()
    if not any(host == allowed or host.startswith(allowed + ":")
               for allowed in ("127.0.0.1", "localhost", "[::1]")):
        return {}

    symbols = {
        inst.pk: f"{inst.exchange.exchange_code}:{inst.trading_symbol}"
        for inst in instruments
        if (inst.exchange.exchange_code in {"NSE", "BSE"} and inst.instrument_type == "EQ")
        or (inst.exchange.exchange_code == "NFO" and inst.instrument_type in {"FUT", "CE", "PE"})
    }
    if not symbols:
        return {}
    auth = read_local_kite_session(org_id=org_id)
    if auth is None:
        return {}
    key, token = auth
    # Cache only quote data, namespaced by the active login and exact contract.
    session_scope = salted_hmac("kite-local-quote", f"{org_id}:{key}:{token}", algorithm="sha256").hexdigest()
    keys = {symbol: f"kite-last-trade:v1:{session_scope}:{symbol}" for symbol in symbols.values()}
    cached = cache.get_many(keys.values())
    missing = [symbol for symbol, cache_key in keys.items() if cache_key not in cached]
    if missing:
        fetched = _fetch_last_trades(key, token, missing, org_id=org_id)
        updates = {keys[symbol]: quote for symbol, quote in fetched.items()}
        if updates:
            cache.set_many(updates, timeout=QUOTE_CACHE_SECONDS)
            cached.update(updates)

    if read_local_kite_session(org_id=org_id) != auth:
        return {}
    now = timezone.now()
    return {
        instrument_id: {
            **cached[keys[symbol]],
            "stale": now - datetime.fromisoformat(cached[keys[symbol]]["timestamp"]) > MAX_FRESH_TRADE_AGE,
        }
        for instrument_id, symbol in symbols.items()
        if keys[symbol] in cached
    }


def _fetch_last_trades(key, token, symbols, *, org_id=None):
    def guard():
        if read_local_kite_session(org_id=org_id) != (key, token):
            raise ValueError("Kite session changed")
    try:
        with paced_read("quote", guard=guard), requests.Session() as session:
            session.trust_env = False
            result = session.request(
                method="GET", url="https://api.kite.trade/quote",
                params={"i": symbols},
                timeout=(3, 5), allow_redirects=False,
                headers={"X-Kite-Version": "3", "Authorization": f"token {key}:{token}"},
            )
        guard()
        if result.status_code != 200:
            record_read(scope_id(org_id, (key, token)), "quote", result.status_code)
            return {}
        data = result.json()["data"]
    except (ValueError, KeyError, TypeError, requests.RequestException):
        record_read(scope_id(org_id, (key, token)), "quote", None)
        return {}
    if not isinstance(data, dict):
        return {}

    now = timezone.now()
    quotes = {}
    for symbol in symbols:
        try:
            quote = data[symbol]
            price = Decimal(str(quote["last_price"]))
            at = datetime.strptime(quote["last_trade_time"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=IST)
            if not price.is_finite() or price <= 0 or at > now:
                continue
        except (ValueError, KeyError, TypeError, InvalidOperation):
            continue
        quotes[symbol] = {
            "last_price": str(price), "timestamp": at.isoformat(), "provider": "Kite Connect (local)",
        }
        ohlc = quote.get("ohlc")
        if isinstance(ohlc, dict):
            for name in ("open", "high", "low", "close"):
                try:
                    value = Decimal(str(ohlc.get(name)))
                except (InvalidOperation, ValueError):
                    continue
                if value.is_finite() and value > 0:
                    quotes[symbol][f"{name}_price"] = str(value)
        volume = quote.get("volume")
        if type(volume) is int and volume >= 0:
            quotes[symbol]["volume"] = volume
    record_read(scope_id(org_id, (key, token)), "quote", 200, data)
    return quotes


def get_local_kite_quote(request, instrument, *, org_id=None):
    return get_local_kite_quotes(request, (instrument,), org_id=org_id).get(instrument.pk)
