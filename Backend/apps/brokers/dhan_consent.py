"""Local Dhan personal API app consent; no broker credentials in redirects."""
from drf_spectacular.utils import extend_schema, inline_serializer, PolymorphicProxySerializer
import json
import re
import secrets
from datetime import datetime
from urllib.parse import urlencode, urlsplit

import requests
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from rest_framework import serializers
from rest_framework.exceptions import NotFound, Throttled
from rest_framework.views import APIView

from apps.brokers import services
from apps.brokers.serializers import UserBrokerAccountSerializer
from apps.organizations.context import resolve_organization_scope
from common import api_schema as schema
from common.exceptions import BrokerIntegrationError, PermissionDeniedError, ValidationError
from common.permissions import IsVerifiedUser, is_platform_super_admin
from common.utilities import success_response
from integrations.brokers.dhan import IST

ORIGIN = "https://auth.dhan.co"
ATTEMPT_TTL = 600
ATOM = re.compile(r"[!-~]+")
LOOPBACK = {"localhost", "127.0.0.1", "::1"}


class DhanConsentCredentials(serializers.Serializer):
    broker_client_id = serializers.RegexField(r"\A[0-9]{1,32}\Z")
    api_key = serializers.RegexField(r"\A[!-~]{1,256}\Z", write_only=True)
    api_secret = serializers.RegexField(r"\A[!-~]{1,512}\Z", write_only=True)
    account_alias = serializers.CharField(max_length=100, allow_blank=True, default="")
    account_id = serializers.IntegerField(min_value=1, required=False)


class DhanConsentFinish(DhanConsentCredentials):
    attempt_id = serializers.RegexField(r"\A[A-Za-z0-9_-]{43}\Z", write_only=True)
    token_id = serializers.RegexField(r"\A[A-Za-z0-9._~+/=-]{1,2048}\Z", write_only=True)


@sensitive_variables()
def request_consent(method, path, params, data):
    failed = BrokerIntegrationError(
        message="Dhan could not verify the consent request. Check the API app details or start a fresh sign-in.",
        code="DHAN_CONSENT_FAILED",
        status_code=400,
    )
    try:
        with requests.Session() as session:
            session.trust_env = False
            response = session.request(
                method, ORIGIN + path, params=params,
                headers={"app_id": data["api_key"], "app_secret": data["api_secret"]},
                allow_redirects=False, timeout=10,
            )
        if response.status_code == 429:
            raise Throttled(wait=10)
        if response.status_code != 200:
            raise failed
        payload = response.json()
    except (requests.RequestException, ValueError):
        raise failed from None
    if not isinstance(payload, dict):
        raise failed
    return payload


@sensitive_variables()
def fingerprint(request, org, broker, data):
    values = [request.user.pk, getattr(org, "pk", None), broker.pk] + [
        data.get(key) for key in ("broker_client_id", "api_key", "api_secret", "account_id", "account_alias")
    ]
    return salted_hmac("wiseinvestor.dhan.consent.v1", json.dumps(values), algorithm="sha256").hexdigest()


@method_decorator(sensitive_post_parameters(), name="dispatch")
class DhanConsentView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        request=schema.staged_request(DhanConsentCredentials, DhanConsentFinish),
        responses={200: PolymorphicProxySerializer(component_name="DhanStageResponse",
            serializers=[schema.success("DhanStartResult", inline_serializer(name="DhanStart", fields={
            "attempt_id": serializers.CharField(),
            "login_url": serializers.CharField(),
        })),
                         schema.success("DhanConnected", UserBrokerAccountSerializer())], resource_type_field_name=None)},
        description="Start with credentials. Finish with the same credentials plus attempt_id and token_id.",
    )
    @sensitive_variables()
    def post(self, request, stage):
        if (not settings.DEBUG or settings.SETTINGS_MODULE != "config.settings.dev"
                or request.META.get("REMOTE_ADDR") not in LOOPBACK
                or urlsplit("//" + request.get_host()).hostname not in LOOPBACK
                or request.META.get("HTTP_X_FORWARDED_FOR")):
            raise PermissionDeniedError(
                message="Dhan personal app setup is available only in local development.",
                code="DHAN_PERSONAL_LOCAL_ONLY",
            )
        if stage not in {"start", "finish"}:
            raise NotFound()
        org, include_unscoped = resolve_organization_scope(request)
        serializer = (DhanConsentCredentials if stage == "start" else DhanConsentFinish)(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        broker = services.resolve_active_broker(request.user, "DHAN", organization=org)
        if not broker or not broker.is_available_for_connection or broker.organization_id not in {None, getattr(org, "pk", None)}:
            raise ValidationError(message="Dhan is not available in this workspace.", code="BROKER_INACTIVE")
        binding = fingerprint(request, org, broker, data)
        client_id = data["broker_client_id"]
        if stage == "start":
            if not cache.add(f"dhan-consent:start:{request.user.pk}", 1, timeout=3):
                raise Throttled(wait=3)
            payload = request_consent("POST", "/app/generate-consent", {"client_id": client_id}, data)
            consent = payload.get("consentAppId")
            if payload.get("status") != "success" or not isinstance(consent, str) or not re.fullmatch(r"[A-Za-z0-9._~-]{1,512}", consent):
                raise ValidationError(message="Dhan did not return a usable consent session.", code="DHAN_CONSENT_FAILED")
            attempt = secrets.token_urlsafe(32)
            cache.set(f"dhan-consent:{attempt}", binding, ATTEMPT_TTL)
            result = {
                "attempt_id": attempt,
                "login_url": ORIGIN + "/login/consentApp-login?" + urlencode({"consentAppId": consent}),
            }
        else:
            attempt = data["attempt_id"]
            key = f"dhan-consent:{attempt}"
            expected = cache.get(key)
            if not isinstance(expected, str) or not constant_time_compare(expected, binding) or not cache.add(key + ":used", 1, ATTEMPT_TTL):
                raise ValidationError(message="Start a fresh Dhan sign-in using the same account and app details.", code="DHAN_CONSENT_INVALID")
            cache.delete(key)
            payload = request_consent("GET", "/app/consumeApp-consent", {"tokenId": data["token_id"]}, data)
            if str(payload.get("dhanClientId", "")) != client_id:
                raise ValidationError(message="Dhan signed in to a different Client ID. Start again with the matching account.", code="BROKER_IDENTITY_MISMATCH")
            token = payload.get("accessToken")
            try:
                expires_at = datetime.fromisoformat(str(payload["expiryTime"]))
                if expires_at.tzinfo is None:
                    expires_at = expires_at.replace(tzinfo=IST)
                if expires_at <= timezone.now():
                    raise ValueError
            except (KeyError, ValueError):
                raise ValidationError(message="Dhan returned an invalid or expired session. Start a new sign-in.", code="DHAN_CONSENT_FAILED") from None
            if not isinstance(token, str) or len(token) > 4096 or not ATOM.fullmatch(token):
                raise ValidationError(message="Dhan did not return a usable session.", code="DHAN_CONSENT_FAILED")
            account = services.connect_with_credentials(
                user=request.user, broker_code="DHAN", access_token=token,
                broker_client_id=client_id, account_alias=data["account_alias"],
                account_id=data.get("account_id"), organization=org,
                include_unscoped=include_unscoped,
                standalone_only=org is None and not is_platform_super_admin(request.user),
                ip_address=request.META.get("REMOTE_ADDR"),
                dhan_consent_expires_at=expires_at,
            )
            result = UserBrokerAccountSerializer(account).data
        response = success_response(data=result)
        response["Cache-Control"] = "no-store"
        return response
