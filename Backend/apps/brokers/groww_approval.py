"""Groww local API-key approval and independent assigned IP diagnostics."""
from drf_spectacular.utils import extend_schema, inline_serializer, PolymorphicProxySerializer
from datetime import datetime
from hashlib import sha256
from ipaddress import ip_address
from urllib.parse import urlsplit

import requests
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from rest_framework import serializers
from rest_framework.exceptions import NotFound, Throttled
from rest_framework.views import APIView

from apps.brokers import services
from apps.brokers.models import UserBrokerAccount
from apps.brokers.serializers import UserBrokerAccountSerializer
from apps.organizations.context import resolve_organization_scope
from common import api_schema as schema
from common.exceptions import BrokerIntegrationError, PermissionDeniedError, ValidationError
from common.permissions import IsVerifiedUser
from common.utilities import success_response
from integrations.brokers.groww import GrowwBrokerAdapter
from integrations.brokers.zerodha_order_egress import assigned_egress_route_for_member

LOOPBACK = {"localhost", "127.0.0.1", "::1"}


class GrowwApprovalCredentials(serializers.Serializer):
    broker_client_id = serializers.RegexField(r"\A[A-Za-z0-9_-]{1,100}\Z", required=False)
    api_key = serializers.RegexField(r"\A[!-~]{1,4096}\Z", write_only=True, required=False)
    api_secret = serializers.RegexField(r"\A[!-~]{1,512}\Z", write_only=True, required=False)
    account_alias = serializers.CharField(max_length=100, allow_blank=True, default="")
    account_id = serializers.IntegerField(min_value=1, required=False)


@sensitive_variables()
def groww_approval_token(key, secret):
    timestamp = str(int(timezone.now().timestamp()))
    headers = {"Authorization": f"Bearer {key}", "X-API-VERSION": "1.0",
               "Accept": "application/json"}
    try:
        response = requests.post(
            "https://api.groww.in/v1/token/api/access",
            headers=headers,
            json={"key_type": "approval",
                  "checksum": sha256((secret + timestamp).encode("utf-8")).hexdigest(),
                  "timestamp": timestamp},
            timeout=10, allow_redirects=False,
        )
        if response.status_code == 429:
            raise Throttled(wait=10)
        if response.status_code != 200:
            raise ValidationError(
                message="Groww did not approve the session. Complete today's approval in Groww Cloud and check your API key and secret.",
                code="GROWW_APPROVAL_REQUIRED",
            )
        payload = response.json()
        if not isinstance(payload, dict) or payload.get("isActive") is not True:
            raise ValueError
        token = payload["token"]
        if not isinstance(token, str) or not token or len(token) > 4096 or any(
            character.isspace() or not character.isprintable() for character in token
        ):
            raise ValueError
        expiry = datetime.fromisoformat(payload["expiry"])
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=GrowwBrokerAdapter.ist)
        if expiry <= timezone.now():
            raise ValueError
        return token, expiry
    except (requests.RequestException, KeyError, TypeError, ValueError):
        raise BrokerIntegrationError(
            message="Groww did not return a usable session. Check today's approval in Groww Cloud.",
            code="GROWW_APPROVAL_FAILED",
        ) from None


def check_api_ip(user, organization):
    route = assigned_egress_route_for_member(user.pk, organization.pk)
    if route is None:
        return {"state": "unassigned"}
    expected = str(route.endpoint.public_ip)
    try:
        # Same default requests network path as the Groww approval and portfolio calls.
        # Do not send the account, credentials or assigned IP to the echo service.
        response = requests.get("https://api.ipify.org", timeout=8, allow_redirects=False)
        if response.status_code != 200:
            return {"state": "unavailable", "assigned_ip": expected}
        observed = ip_address(response.text.strip())
    except (requests.RequestException, ValueError):
        return {"state": "unavailable", "assigned_ip": expected}
    return {"state": "match" if observed == ip_address(expected) else "mismatch",
            "assigned_ip": expected}


@method_decorator(sensitive_post_parameters(), name="dispatch")
class GrowwApprovalView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        request=GrowwApprovalCredentials,
        responses={200: PolymorphicProxySerializer(component_name="GrowwStageResponse",
            serializers=[schema.success("GrowwStartResult", inline_serializer(name="GrowwIp", fields={
            "state": serializers.CharField(),
            "assigned_ip": serializers.CharField(required=False),
        })),
                         schema.success("GrowwConnected", UserBrokerAccountSerializer())], resource_type_field_name=None)},
        description="The ip stage checks the assigned address without credentials. The connect stage returns the linked account.",
    )
    @sensitive_variables()
    def post(self, request, stage):
        if (not settings.DEBUG or settings.SETTINGS_MODULE != "config.settings.dev"
                or request.META.get("REMOTE_ADDR") not in LOOPBACK
                or urlsplit("//" + request.get_host()).hostname not in LOOPBACK
                or request.META.get("HTTP_X_FORWARDED_FOR")):
            raise PermissionDeniedError(
                message="Groww personal setup is available only in local development.",
                code="GROWW_PERSONAL_LOCAL_ONLY",
            )
        if stage not in {"connect", "ip"}:
            raise NotFound()
        organization, _ = resolve_organization_scope(request)
        broker = services.resolve_active_broker(
            request.user, "GROWW", organization=organization, include_inactive=True,
        )
        if not organization or not broker or not broker.is_public or not broker.is_available_for_connection or broker.organization_id != organization.pk:
            raise ValidationError(message="Groww isn't enabled in this organization.", code="BROKER_INACTIVE")
        if not cache.add(f"groww-approval:{stage}:{request.user.pk}:{organization.pk}", 1, timeout=4):
            raise Throttled(wait=4)
        if stage == "ip":
            result = check_api_ip(request.user, organization)
        else:
            serializer = GrowwApprovalCredentials(data=request.data)
            serializer.is_valid(raise_exception=True)
            data = serializer.validated_data
            account_id = data.get("account_id")
            client_id = data.get("broker_client_id", "")
            key, secret = data.get("api_key"), data.get("api_secret")
            if account_id:
                prior = services.get_account_for_user(
                    request.user, account_id, organization=organization, include_unscoped=False,
                )
                if prior.broker_id != broker.pk or prior.status == UserBrokerAccount.Status.DISCONNECTED:
                    raise ValidationError(message="Select an existing Groww account in this organization.", code="INVALID_BROKER_ACCOUNT")
                if client_id and client_id.upper() != prior.broker_client_id.upper():
                    raise ValidationError(message="The Groww Client ID does not match this account.", code="BROKER_IDENTITY_MISMATCH")
                client_id = prior.broker_client_id
                if key is None and secret is None and prior.has_credentials:
                    try:
                        key, secret = prior.get_api_key(), prior.get_api_secret()
                    except ValueError:
                        raise ValidationError(message="Re-enter the Groww API key and secret.", code="GROWW_CREDENTIALS_REQUIRED") from None
            if not client_id or not key or not secret:
                raise ValidationError(message="Enter the Groww Client ID, API key and API secret.", code="GROWW_CREDENTIALS_REQUIRED")
            token, expiry = groww_approval_token(key, secret)
            account = services.connect_with_credentials(
                user=request.user, broker_code="GROWW", access_token=token,
                account_id=account_id, account_alias=data["account_alias"],
                broker_client_id=client_id, organization=organization,
                include_unscoped=False, ip_address=request.META.get("REMOTE_ADDR"),
                groww_approval=(key, secret, expiry),
            )
            result = UserBrokerAccountSerializer(account).data
        response = success_response(data=result)
        response["Cache-Control"] = "no-store"
        return response
