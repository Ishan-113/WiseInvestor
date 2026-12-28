"""Fail-closed assigned-IP routing for opt-in development environments."""
from ipaddress import ip_address
import json
import re
from urllib.parse import quote, urlsplit

import requests
from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.views.decorators.debug import sensitive_variables

from integrations.brokers.exceptions import BrokerConfigurationError


def _unavailable():
    return BrokerConfigurationError(
        message="No matching static IP route is configured for this Zerodha account.",
        code="ZERODHA_STATIC_ROUTE_UNAVAILABLE",
    )


class _AssignedProxySession(requests.Session):
    allowed_host = "api.kite.trade"
    allowed_paths = None

    def request(self, method, url, **kwargs):
        target = urlsplit(url)
        if target.scheme != "https" or target.netloc != self.allowed_host:
            raise _unavailable()
        if self.allowed_paths is not None and (
            target.path not in self.allowed_paths or target.query or target.fragment
        ):
            raise _unavailable()
        kwargs["allow_redirects"] = False
        kwargs["verify"] = True
        return super().request(method, url, **kwargs)


def assigned_egress_route(account):
    """Read the user's active assignment within their broker account's tenant."""
    if account is None:
        return None
    return assigned_egress_route_for_member(account.user_id, account.organization_id)


def assigned_egress_route_for_member(user_id, organization_id):
    from apps.organizations.models import OrganizationEgressAssignment

    if not user_id or not organization_id:
        return None
    route = OrganizationEgressAssignment.objects.select_related("endpoint").filter(
        membership__user_id=user_id,
        membership__user__is_active=True,
        membership__organization_id=organization_id,
        membership__organization__is_active=True,
        membership__is_active=True,
        endpoint__organization_id=organization_id,
        endpoint__is_active=True,
        released_at__isnull=True,
    ).first()
    return route


def assigned_egress_endpoint(account):
    route = assigned_egress_route(account)
    return route.endpoint if route else None

def route_is_enforced():
    return bool(
        getattr(settings, "ZERODHA_LOCAL_EGRESS_REQUIRED", False)
        or getattr(settings, "ZERODHA_LOCAL_DATABASE_EGRESS", False)
    )


def credential_binding(account, assignment):
    endpoint = assignment.endpoint
    return [
        account.pk, account.organization_id, account.user_id,
        assignment.pk, endpoint.pk, str(endpoint.public_ip),
        endpoint.proxy_scheme, endpoint.proxy_host, endpoint.proxy_port,
    ]


def assigned_proxy_url(endpoint, username, password):
    if not isinstance(username, str) or not isinstance(password, str):
        raise _unavailable()
    if not username or not password or endpoint.proxy_scheme != "https":
        raise _unavailable()
    host = endpoint.proxy_host
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*|[0-9A-Fa-f:]+", host):
        raise _unavailable()
    if ":" in host:
        try:
            if ip_address(host).version != 6:
                raise _unavailable()
        except ValueError:
            raise _unavailable() from None
        host = f"[{host}]"
    if not 1 <= endpoint.proxy_port <= 65535:
        raise _unavailable()
    return f"https://{quote(username, safe='')}:{quote(password, safe='')}@{host}:{endpoint.proxy_port}"


def _proxy_cipher():
    try:
        return Fernet(getattr(settings, "ZERODHA_PROXY_ENCRYPTION_KEY", "").encode("ascii"))
    except (ValueError, UnicodeError):
        raise _unavailable() from None


def protect_proxy_credentials(data):
    return _proxy_cipher().encrypt(json.dumps(data).encode("utf-8")).decode("ascii")


def _database_proxy_url(account, assignment):
    from apps.organizations.models import LocalZerodhaEgressCredential
    if not getattr(settings, "ZERODHA_LOCAL_DATABASE_EGRESS", False):
        return None
    entry = LocalZerodhaEgressCredential.objects.filter(account_id=account.pk).first()
    if entry is None:
        return None
    # A previous credential must never remain valid after reassignment or edits.
    if entry.assignment_id != assignment.pk:
        raise _unavailable()
    try:
        data = json.loads(_proxy_cipher().decrypt(entry.credential_encrypted.encode("ascii")))
        if data["route"] != credential_binding(account, assignment):
            raise _unavailable()
        return assigned_proxy_url(assignment.endpoint, data["username"], data["password"])
    except (InvalidToken, ValueError, TypeError, KeyError):
        raise _unavailable() from None



def _verified_route_config(account):
    routes = getattr(settings, "ZERODHA_LOCAL_EGRESS_ROUTES", {})
    if not isinstance(routes, dict):
        raise _unavailable()
    key = str(account.pk)
    if key in routes:
        config = routes[key]
    elif not routes and account.pk == getattr(settings, "ZERODHA_LOCAL_EGRESS_ACCOUNT_ID", 0):
        # Compatibility with the original one-account configuration.
        config = {
            "verified": getattr(settings, "ZERODHA_LOCAL_EGRESS_VERIFIED", False),
            "public_ip": getattr(settings, "ZERODHA_LOCAL_EGRESS_PUBLIC_IP", ""),
            "proxy_url": getattr(settings, "ZERODHA_LOCAL_EGRESS_PROXY_URL", ""),
        }
    else:
        raise _unavailable()
    if not isinstance(config, dict) or config.get("verified") is not True:
        raise _unavailable()
    return config


def local_order_session(account):
    if not settings.DEBUG or not route_is_enforced() or account is None:
        raise _unavailable()
    assignment = assigned_egress_route(account)
    if assignment is None:
        raise _unavailable()
    endpoint = assignment.endpoint
    proxy_url = _database_proxy_url(account, assignment)
    if proxy_url is not None:
        return _session_for_proxy(proxy_url)
    if not getattr(settings, "ZERODHA_LOCAL_EGRESS_REQUIRED", False):
        raise _unavailable()
    config = _verified_route_config(account)
    proxy_url = config.get("proxy_url")
    expected_ip = config.get("public_ip")
    if not isinstance(proxy_url, str) or not isinstance(expected_ip, str):
        raise _unavailable()
    try:
        proxy = urlsplit(proxy_url)
        valid = (
            ip_address(expected_ip) == ip_address(endpoint.public_ip)
            and proxy.scheme == endpoint.proxy_scheme == "https"
            and proxy.hostname == endpoint.proxy_host.lower()
            and (proxy.port or 443) == endpoint.proxy_port
            and proxy.path in {"", "/"}
            and not proxy.query
            and not proxy.fragment
            and not any(c.isspace() for c in proxy_url)
        )
    except ValueError:
        raise _unavailable() from None
    if not valid:
        raise _unavailable()

    return _session_for_proxy(proxy_url)


def dhan_order_session(account):
    """Use only this Dhan account's enrolled tenant route; never fall back."""
    from integrations.brokers.dhan import DhanBrokerAdapter

    broker = getattr(account, "broker", None)
    if not (
        settings.DEBUG and getattr(settings, "ZERODHA_LOCAL_DATABASE_EGRESS", False)
        and broker and broker.broker_code == "DHAN" and broker.is_active
        and DhanBrokerAdapter.is_configured(broker.configuration)
        and account.is_usable
    ):
        raise _dhan_unavailable()
    endpoint = assigned_egress_route(account)
    if endpoint is None:
        raise _dhan_unavailable()
    try:
        proxy_url = _database_proxy_url(account, endpoint)
    except BrokerConfigurationError:
        raise _dhan_unavailable() from None
    if proxy_url is None:
        raise _dhan_unavailable()
    return _session_for_proxy(proxy_url, allowed_host="api.dhan.co")


def _dhan_unavailable():
    return BrokerConfigurationError(
        message="Dhan trading needs a connected account with a verified assigned static IP.",
        code="DHAN_STATIC_ROUTE_UNAVAILABLE",
    )


def _session_for_proxy(proxy_url, *, allowed_host="api.kite.trade", allowed_paths=None):
    session = _AssignedProxySession()
    session.allowed_host = allowed_host
    session.allowed_paths = allowed_paths
    session.trust_env = False
    session.proxies = {"https": proxy_url}
    return session



def shoonya_personal_order_policy(account):
    """Gate local personal orders separately from the hosted vendor allowlist.

    A broker-wide approved connection-based catalog needs no per-account IDs.
    Existing pilot catalogs retain the narrower policy until deliberately transitioned.
    """
    broker = getattr(account, "broker", None)
    config = (broker.configuration or {}) if broker else {}
    if not (
        settings.DEBUG and settings.SETTINGS_MODULE == "config.settings.dev"
        and broker and broker.broker_code == "SHOONYA" and broker.is_active
        and broker.supports_orders and config.get("personal_oauth") is True
        and account.is_usable and broker.organization_id == account.organization_id
    ):
        return False
    if config.get("personal_connection_orders_enabled") is True:
        return True
    approved_ids = {value.strip() for value in str(
        getattr(settings, "SHOONYA_APPROVED_ORDER_ACCOUNT_IDS", "")
    ).split(",") if value.strip().isdecimal()}
    return config.get("personal_orders_enabled") is True and str(account.pk) in approved_ids


def shoonya_order_session(account):
    """Route an eligible personal account through its verified assigned IP.

    Keep account-specific enrollments authoritative. If none exists, reuse only
    an explicitly verified member enrollment for this exact active assignment;
    the auth/read session itself never gains order endpoints.
    """
    error = BrokerConfigurationError(
        message="Shoonya orders need a verified assigned static IP for this account.",
        code="SHOONYA_STATIC_ROUTE_UNAVAILABLE",
    )
    if not (getattr(settings, "ZERODHA_LOCAL_DATABASE_EGRESS", False)
            and shoonya_personal_order_policy(account)):
        raise error
    try:
        assignment = _shoonya_member_assignment(account.user_id, account.organization_id)
        # Invalid or mismatched explicit account enrollment must fail closed.
        proxy_url = _database_proxy_url(account, assignment)
        if proxy_url is None:
            proxy_url = _member_auth_proxy(assignment, allow_account_fallback=False)
    except BrokerConfigurationError:
        raise error from None
    return _session_for_proxy(proxy_url, allowed_host="api.shoonya.com")


def member_credential_binding(assignment):
    endpoint = assignment.endpoint
    membership = assignment.membership
    return [
        "member-auth-v1", membership.pk, membership.organization_id, membership.user_id,
        assignment.pk, endpoint.pk, str(endpoint.public_ip), endpoint.proxy_scheme,
        endpoint.proxy_host, endpoint.proxy_port,
    ]


def _shoonya_auth_unavailable():
    return BrokerConfigurationError(
        message="Shoonya connection needs a verified assigned static IP route. Ask your local operator to enroll your member's assigned proxy before requesting a fresh authorization code.",
        code="SHOONYA_AUTH_STATIC_ROUTE_UNAVAILABLE",
    )


@sensitive_variables()
def _member_auth_proxy(assignment, *, allow_account_fallback=True):
    from apps.organizations.models import LocalMemberAuthEgressCredential, LocalZerodhaEgressCredential

    entry = LocalMemberAuthEgressCredential.objects.filter(assignment=assignment).first()
    if entry is not None:
        # An explicit enrollment cannot fall back to older account credentials.
        try:
            data = json.loads(_proxy_cipher().decrypt(entry.credential_encrypted.encode("ascii")))
            if data["route"] != member_credential_binding(assignment):
                raise _shoonya_auth_unavailable()
            return assigned_proxy_url(assignment.endpoint, data["username"], data["password"])
        except (InvalidToken, ValueError, TypeError, KeyError, BrokerConfigurationError):
            raise _shoonya_auth_unavailable() from None
    if not allow_account_fallback:
        raise _shoonya_auth_unavailable()
    # Compatibility only for an existing, already verified envelope bound to this
    # exact active member's account and assignment. Never reuse another member.
    entries = LocalZerodhaEgressCredential.objects.select_related("account", "account__broker").filter(
        assignment=assignment, account__user_id=assignment.membership.user_id,
        account__organization_id=assignment.membership.organization_id,
        account__broker__is_active=True, account__is_connected=True,
    ).order_by("-verified_at", "pk")
    for entry in entries:
        try:
            proxy_url = _database_proxy_url(entry.account, assignment)
            if proxy_url:
                return proxy_url
        except BrokerConfigurationError:
            continue
    raise _shoonya_auth_unavailable()


def _shoonya_member_assignment(user_id, organization_id):
    if not (settings.DEBUG and settings.SETTINGS_MODULE == "config.settings.dev"
            and getattr(settings, "ZERODHA_LOCAL_DATABASE_EGRESS", False)):
        raise _shoonya_auth_unavailable()
    assignment = assigned_egress_route_for_member(user_id, organization_id)
    if (assignment is None or assignment.membership.signup_plan == "FREE"
            or ip_address(assignment.endpoint.public_ip).version != 4):
        raise _shoonya_auth_unavailable()
    return assignment


def shoonya_member_route_ready(user_id, organization_id):
    """Local envelope preflight only; does not contact a broker or attest its whitelist."""
    try:
        _member_auth_proxy(_shoonya_member_assignment(user_id, organization_id))
        return True
    except BrokerConfigurationError:
        return False


_SHOONYA_AUTH_READ_PATHS = frozenset(
    f"/NorenWClientAPI/{operation}" for operation in
    ("GenAcsTok", "Limits", "Holdings", "PositionBook", "GetQuotes", "OrderBook", "TradeBook")
)


@sensitive_variables()
def shoonya_member_session(user_id, organization_id, *, verify_ip=False):
    """Only the active member's verified proxy, restricted to OAuth exchange and reads.

    The browser's broker-hosted sign-in remains separate. This new enrollment can
    be completed before linking ANY broker. It cannot route order submissions.
    """
    assignment = _shoonya_member_assignment(user_id, organization_id)
    proxy_url = _member_auth_proxy(assignment)
    try:
        if verify_ip:
            # No broker payload is sent to the public-IP echo service. Fail closed
            # before touching the single-use broker authorization code.
            with _session_for_proxy(proxy_url, allowed_host="api.ipify.org") as probe:
                response = probe.get("https://api.ipify.org", timeout=8, allow_redirects=False)
                if response.status_code != 200 or ip_address(response.text.strip()) != ip_address(assignment.endpoint.public_ip):
                    raise _shoonya_auth_unavailable()
        return _session_for_proxy(proxy_url, allowed_host="api.shoonya.com", allowed_paths=_SHOONYA_AUTH_READ_PATHS)
    except (BrokerConfigurationError, requests.RequestException, ValueError):
        raise _shoonya_auth_unavailable() from None
