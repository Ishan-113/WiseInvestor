"""Single-member local Upstox portfolio OAuth: no trading or vendor authorization."""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import requests
from django.conf import settings
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from common.exceptions import BrokerIntegrationError, PermissionDeniedError, ValidationError
from common.middleware import local_pilot_request
from integrations.brokers.base import BrokerAdapter, BrokerAuthResult, BrokerCapabilities, BrokerProfileData
from integrations.brokers.exceptions import BrokerOperationNotSupportedError, BrokerRateLimitError, BrokerSessionExpiredError
from integrations.brokers.hosted_portfolio import UpstoxPortfolio

ORIGIN = "https://api.upstox.com"
REDIRECT = "http://127.0.0.1:5173/upstox-personal-callback.html"
MARKER = "personal_upstox_local"
_READ_PATHS = frozenset(("/v2/user/profile", "/v2/user/get-funds-and-margin", "/v2/portfolio/long-term-holdings", "/v2/portfolio/short-term-positions"))


def pilot_membership(user_id, org_id):
    from apps.organizations.models import OrganizationMembership
    if not (settings.DEBUG and getattr(settings, "UPSTOX_PERSONAL_LOCAL_DEV", False)) or not user_id or not org_id:
        return None
    key = getattr(settings, "UPSTOX_PERSONAL_PILOT_MEMBERSHIP_ID", 0)
    if not isinstance(key, int) or key <= 0:
        return None
    return OrganizationMembership.objects.filter(pk=key,user_id=user_id,organization_id=org_id,
        is_active=True,user__is_active=True,user__is_verified=True,organization__is_active=True).first()


def is_personal_upstox(account):
    return account is not None and account.broker.broker_code == "UPSTOX" and (account.metadata or {}).get(MARKER) is True


def pilot_denied():
    return PermissionDeniedError(message="Upstox personal OAuth is available only to the explicitly enabled local member on this private development instance.", code="UPSTOX_PERSONAL_LOCAL_ONLY")


@sensitive_variables()
def _request_json(method, path, *, data=None, token=None):
    if not local_pilot_request():
        raise pilot_denied()
    if not ((method == "POST" and path == "/v2/login/authorization/token" and data is not None and token is None)
            or (method == "GET" and path in _READ_PATHS and token and data is None)):
        raise BrokerOperationNotSupportedError(message="This private Upstox pilot only supports authentication and portfolio reads.")
    headers = {"Accept":"application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        with requests.Session() as session:
            session.trust_env = False
            response = session.request(method, ORIGIN + path, headers=headers, data=data, timeout=10, allow_redirects=False, verify=True)
        if response.status_code == 429:
            raise BrokerRateLimitError()
        if token and response.status_code in (401,403):
            raise BrokerSessionExpiredError()
        if response.status_code != 200:
            raise BrokerIntegrationError(message="Upstox rejected the request. Check app authorization or start a fresh sign-in.",code="UPSTOX_PERSONAL_REJECTED",status_code=400)
        result = response.json()
    except (requests.RequestException, ValueError):
        raise BrokerIntegrationError(message="Upstox service is unavailable.",code="UPSTOX_PERSONAL_UNAVAILABLE") from None
    if not isinstance(result,dict):
        raise BrokerIntegrationError(message="Upstox returned an invalid response.")
    return result


class LocalPersonalUpstoxAdapter(UpstoxPortfolio, BrokerAdapter):
    broker_code = "UPSTOX"

    def __init__(self, *, owner_id, organization_id, **kwargs):
        super().__init__(**kwargs)
        self.owner_id=owner_id
        self.organization_id=organization_id

    @classmethod
    def get_capabilities(cls, configuration=None):
        return BrokerCapabilities(authentication=True, profile=True, funds=True, holdings=True, positions=True)

    def _ensure_enabled(self):
        if not local_pilot_request() or not pilot_membership(self.owner_id,self.organization_id):
            raise pilot_denied()

    @sensitive_variables()
    def authenticate(self,user,credentials):
        self._ensure_enabled()
        if user.pk != self.owner_id: raise pilot_denied()
        result=_request_json("POST","/v2/login/authorization/token",data={
            "code":credentials["code"],"client_id":credentials["api_key"],"client_secret":credentials["api_secret"],
            "redirect_uri":REDIRECT,"grant_type":"authorization_code"})
        if result.get("is_active") is False or ("user_type" in result and str(result["user_type"]).strip().casefold() != "individual"):
            raise ValidationError(message="This Upstox account is not an active individual account.",code="BROKER_IDENTITY_MISMATCH")
        expected=credentials["broker_client_id"]
        identity=result.get("user_id"); token=result.get("access_token")
        if identity != expected:
            raise ValidationError(message="Upstox returned a different user ID. Nothing was linked.",code="BROKER_IDENTITY_MISMATCH")
        if not isinstance(token,str) or not token or len(token)>16384 or any(c.isspace() for c in token):
            raise BrokerIntegrationError(message="Upstox did not return a valid session.")
        local=timezone.now().astimezone(ZoneInfo("Asia/Kolkata"))
        expiry=datetime.combine(local.date(),time(3,30),tzinfo=local.tzinfo)
        if local>=expiry: expiry+=timedelta(days=1)
        return BrokerAuthResult(client_id=identity,access_token=token,expires_at=expiry)

    def _upstox_data(self,path):
        self._ensure_enabled()
        if not self.access_token: raise BrokerSessionExpiredError()
        row=_request_json("GET",path,token=self.access_token)
        if row.get("status") != "success" or "data" not in row:
            raise BrokerIntegrationError(message="Upstox returned an invalid portfolio response.")
        return row["data"]

    def get_profile(self):
        row=self._upstox_data("/v2/user/profile")
        if not isinstance(row,dict) or row.get("user_id") != self.client_id:
            raise ValidationError(message="Upstox profile did not match this account.",code="BROKER_IDENTITY_MISMATCH")
        name=row.get("user_name")
        return BrokerProfileData(client_id=self.client_id,name=name if isinstance(name,str) else "",broker_name="Upstox")

    def validate_session(self):
        try:
            self.get_profile()
        except BrokerSessionExpiredError:
            return False
        return True

    def _unsupported(self,*args,**kwargs):
        raise BrokerOperationNotSupportedError(message="This private Upstox account is read-only. Orders are not enabled.")

    get_quotes = place_order = modify_order = cancel_order = get_order_book = get_trade_book = check_registered_ip = _unsupported
