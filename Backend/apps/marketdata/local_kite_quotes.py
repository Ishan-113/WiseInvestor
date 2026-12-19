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


def save_local_kite_session(token):
    path = local_session_path()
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


def get_local_kite_quote(request, instrument):
    path = local_session_path()
    if (
        path is None
        or request.META.get("REMOTE_ADDR") not in LOOPBACK
        or not request.get_host().startswith(("127.0.0.1:", "localhost:", "[::1]:"))
           and request.get_host() not in {"127.0.0.1", "localhost", "[::1]"}
        or any(h == "HTTP_FORWARDED" or h.startswith("HTTP_X_FORWARDED_") for h in request.META)
        or instrument.exchange.exchange_code != "NSE"
        or instrument.instrument_type != "EQ"
    ):
        return None
    key = settings.INSTRUMENT_API_KEY
    now = timezone.now()
    symbol = f"NSE:{instrument.trading_symbol}"
    try:
        saved = json.loads(decrypt_secret(path.read_text(encoding="ascii")))
        if not key or saved["key"] != key or datetime.fromisoformat(saved["expires"]) <= now:
            return None
        with requests.Session() as session:
            session.trust_env = False
            result = session.request(
                method="GET", url="https://api.kite.trade/quote",
                params={"i": symbol}, timeout=(3, 5), allow_redirects=False,
                headers={"X-Kite-Version": "3", "Authorization": f"token {key}:{saved['token']}"},
            )
        if result.status_code != 200:
            return None
        quote = result.json()["data"][symbol]
        price = Decimal(str(quote["last_price"]))
        at = datetime.strptime(quote["last_trade_time"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=IST)
        if not price.is_finite() or price <= 0 or at > now:
            return None
    except (OSError, ValueError, KeyError, TypeError, InvalidOperation, requests.RequestException):
        return None
    return {
        "last_price": str(price), "timestamp": at.isoformat(), "provider": "Kite Connect (local)",
        "stale": now - at > timedelta(minutes=2),
    }
