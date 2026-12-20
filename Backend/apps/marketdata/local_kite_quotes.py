"""Developer-only Kite read access for the localhost analyst workbench."""
import json
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from tempfile import NamedTemporaryFile
from zoneinfo import ZoneInfo

import requests
from django.conf import settings
from django.utils import timezone

from common.utilities import decrypt_secret, encrypt_secret

IST = ZoneInfo("Asia/Kolkata")
LOOPBACK = {"127.0.0.1", "::1"}


def local_session_path():
    path = getattr(settings, "KITE_LOCAL_QUOTE_SESSION_FILE", None)
    return Path(path) if settings.DEBUG and path else None


def session_file(org_id):
    path = local_session_path()
    if path and org_id is not None:
        return path.with_name(f"v55-{int(org_id)}.session")
    return path


def save_local_kite_session(token, *, org_id=None):
    path = session_file(org_id)
    if path is None:
        raise ValueError("Kite quote sessions are local only.")
    now = timezone.now().astimezone(IST)
    cutoff = now.replace(hour=6, minute=0, second=0, microsecond=0)
    if cutoff <= now:
        cutoff += timedelta(days=1)
    payload = json.dumps({"token": token, "key": settings.INSTRUMENT_API_KEY, "expires": cutoff.isoformat()})
    encrypted = encrypt_secret(payload)
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="ascii", dir=path.parent, delete=False) as file:
        tmp = Path(file.name)
        file.write(encrypted)
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def read_local_kite_session(*, org_id=None) -> tuple[str, str] | None:
    path = session_file(org_id)
    if org_id is not None and path and not path.exists():
        return read_local_kite_session()
    key = settings.INSTRUMENT_API_KEY
    if path is None or not key:
        return None
    try:
        saved = json.loads(decrypt_secret(path.read_text(encoding="ascii")))
        if saved["key"] != key or datetime.fromisoformat(saved["expires"]) <= timezone.now():
            return None
        token = saved["token"]
        if not isinstance(token, str) or not token.strip():
            return None
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return key, token


def get_local_kite_quotes(request, instruments):
    """Fetch the last actual trades for one page of visible cash and NFO instruments."""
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
        if (inst.exchange.exchange_code == "NSE" and inst.instrument_type == "EQ")
        or (inst.exchange.exchange_code == "NFO" and inst.instrument_type in {"FUT", "CE", "PE"})
    }
    auth = read_local_kite_session() if symbols else None
    if auth is None:
        return {}
    key, token = auth
    try:
        with requests.Session() as session:
            session.trust_env = False
            result = session.request(
                method="GET", url="https://api.kite.trade/quote",
                params={"i": list(dict.fromkeys(symbols.values()))},
                timeout=(3, 5), allow_redirects=False,
                headers={"X-Kite-Version": "3", "Authorization": f"token {key}:{token}"},
            )
        if result.status_code != 200:
            return {}
        data = result.json()["data"]
    except (ValueError, KeyError, TypeError, requests.RequestException):
        return {}
    if not isinstance(data, dict):
        return {}

    now = timezone.now()
    quotes = {}
    for instrument_id, symbol in symbols.items():
        try:
            quote = data[symbol]
            price = Decimal(str(quote["last_price"]))
            at = datetime.strptime(quote["last_trade_time"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=IST)
            if not price.is_finite() or price <= 0 or at > now:
                continue
        except (ValueError, KeyError, TypeError, InvalidOperation):
            continue
        quotes[instrument_id] = {
            "last_price": str(price), "timestamp": at.isoformat(), "provider": "Kite Connect (local)",
            "stale": now - at > timedelta(minutes=2),
        }
        ohlc = quote.get("ohlc")
        if isinstance(ohlc, dict):
            for name in ("open", "high", "low", "close"):
                try:
                    value = Decimal(str(ohlc.get(name)))
                except (InvalidOperation, ValueError):
                    continue
                if value.is_finite() and value > 0:
                    quotes[instrument_id][f"{name}_price"] = str(value)
        volume = quote.get("volume")
        if type(volume) is int and volume >= 0:
            quotes[instrument_id]["volume"] = volume
    return quotes


def get_local_kite_quote(request, instrument):
    if instrument.exchange.exchange_code != "NSE" or instrument.instrument_type != "EQ":
        return None
    return get_local_kite_quotes(request, (instrument,)).get(instrument.pk)
