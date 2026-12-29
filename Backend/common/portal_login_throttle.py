"""Rate-limit native HTML login POSTs independently of DRF throttles."""
import json
from ipaddress import ip_address

from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse
from django.utils.crypto import salted_hmac
from django.utils.deprecation import MiddlewareMixin


LOGIN_ROUTES = frozenset({"superadmin:login", "org_portal:login", "admin:login"})


def _cache_key(parts):
    # Constant-length cache keys; no plaintext identity, address or password.
    return "portal-login:v1:" + salted_hmac(
        "portal-login-throttle", json.dumps(parts, ensure_ascii=True), algorithm="sha256"
    ).hexdigest()


def _increment(key, window):
    # Fixed window; cache.add and incr are atomic in production Redis.
    # Retry once if the key expires between add and incr.
    for _ in range(2):
        if cache.add(key, 1, timeout=window):
            return 1
        try:
            return cache.incr(key)
        except ValueError:
            continue
    raise RuntimeError("Portal login rate counter unavailable")


def _limit_response(code, window):
    text = (
        "Too many login attempts. Please try again later."
        if code == 429
        else "Sign-in temporarily unavailable. Please try again later."
    )
    return HttpResponse(
        text, status=code, content_type="text/plain; charset=utf-8",
        headers={"Retry-After": str(window), "Cache-Control": "no-store"},
    )


class PortalLoginThrottleMiddleware(MiddlewareMixin):
    """Count attempts per identity, immediate network peer, route and tenant."""

    def process_view(self, request, view_func, view_args, view_kwargs):
        route = getattr(request.resolver_match, "view_name", None)
        if request.method != "POST" or route not in LOGIN_ROUTES:
            return None

        tenant = view_kwargs.get("organization_slug", "")
        field = "username" if route == "admin:login" else "email"
        identity = request.POST.get(field, "").strip().casefold()
        if not identity or len(identity) > 255:
            identity = "<invalid>"

        window = max(1, settings.PORTAL_LOGIN_WINDOW_SECONDS)
        limit = max(1, settings.PORTAL_LOGIN_ATTEMPTS)
        # REMOTE_ADDR is the immediate network peer, not a claimed forwarding
        # header. Behind a shared ingress this may be the proxy, so real-client
        # enforcement requires verified ingress topology (see security memo).
        try:
            peer = str(ip_address(request.META.get("REMOTE_ADDR", "")))
        except ValueError:
            peer = "<unknown>"
        try:
            # Optional direct-ingress spraying protection. Do not enable behind
            # shared reverse proxies/NAT without a verified trustworthy peer address.
            if settings.PORTAL_LOGIN_DIRECT_PEER_ATTEMPTS > 0 and peer != "<unknown>":
                if _increment(
                    _cache_key(("peer", route, tenant, peer)), window
                ) > settings.PORTAL_LOGIN_DIRECT_PEER_ATTEMPTS:
                    return _limit_response(429, window)

            if _increment(_cache_key(("identity-peer", route, tenant, identity, peer)), window) > limit:
                return _limit_response(429, window)
        except Exception:
            # A failed cache must not silently disable password-attempt protection.
            # Never log submitted credentials or identities here.
            return _limit_response(503, window)
        return None
