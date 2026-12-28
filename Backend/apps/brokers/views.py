"""DRF API views for broker catalog, connection lifecycle, sync, and settings."""
import re
from urllib.parse import urlencode, urlsplit

from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse
from django.shortcuts import render
from django.utils.html import escape
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_post_parameters
from rest_framework.exceptions import Throttled
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from apps.brokers import services
from apps.brokers.hosted_login import issue_receipt
from apps.brokers.models import Broker
from apps.brokers.serializers import (
    BrokerAccountLimitSerializer,
    BrokerAccountSettingsSerializer,
    BrokerCallbackSerializer,
    BrokerConnectSerializer,
    BrokerConnectionEventSerializer,
    BrokerCredentialsConnectSerializer,
    BrokerSerializer,
    UserBrokerAccountSerializer,
    ZerodhaCredentialsSerializer,
)
from apps.organizations.context import (
    resolve_organization_scope,
    resolve_request_organization,
)
from common import api_schema as schema
from common.exceptions import BrokerIntegrationError, PermissionDeniedError, ValidationError
from common.permissions import IsAdminRole, IsVerifiedUser, is_platform_super_admin
from common.utilities import success_response
from integrations.brokers.exceptions import BrokerSessionExpiredError
from integrations.brokers.factory import BrokerAdapterFactory
from integrations.brokers.upstox_personal import pilot_membership
from common.middleware import local_pilot_request
from integrations.brokers.hosted_login import HOSTED_ADAPTERS
from integrations.brokers.zerodha_order_egress import (
    assigned_egress_endpoint, assigned_egress_route_for_member, shoonya_member_route_ready,
)


def _request_organization(request):
    return resolve_request_organization(request, required=False, auto_single=True)


def _client_ip(request) -> str | None:
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        return forwarded.split(",")[0].strip() or None
    return request.META.get("REMOTE_ADDR") or None


def _standalone_only(request, org) -> bool:
    return org is None and not is_platform_super_admin(request.user)


class BrokerListView(APIView):
    """List the broker catalog available to the authenticated user."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Brokers"],
        summary="List supported brokers",
        responses={200: BrokerSerializer(many=True)},
    )
    def get(self, request):
        include_inactive = request.query_params.get("include_inactive") == "true"
        organization, _ = resolve_organization_scope(request)
        brokers = services.list_catalog_for_user(
            request.user,
            organization=organization,
            include_inactive=include_inactive,
        )
        personal_member = pilot_membership(request.user.pk, organization.pk if organization else None) if local_pilot_request() else None
        if personal_member is not None and not any(b.broker_code == "UPSTOX" for b in brokers):
            personal_broker = services.resolve_active_broker(request.user, "UPSTOX", organization=organization, include_inactive=True)
            if personal_broker and personal_broker.organization_id == organization.pk and personal_broker.is_public:
                brokers.append(personal_broker)
        if not is_platform_super_admin(request.user):
            brokers = [broker for broker in brokers if broker.is_public]
        assignment = assigned_egress_route_for_member(
            request.user.pk, organization.pk if organization else None,
        )
        response = success_response(data=BrokerSerializer(
            brokers, many=True, context={
                "execution_ip": str(assignment.endpoint.public_ip) if assignment else None,
                "upstox_personal_org_id": organization.pk if personal_member is not None else None,
                "shoonya_auth_route_ready": shoonya_member_route_ready(
                    request.user.pk, organization.pk if organization else None,
                ),
            },
        ).data)
        response["Cache-Control"] = "private, no-store"
        return response


BROKER_CONNECTION = schema.success("BrokerConnection",
    broker_id=serializers.IntegerField(),
    broker_code=serializers.CharField(),
    broker_name=serializers.CharField(),
    connection_mode=serializers.CharField(),
    adapter_ready=serializers.BooleanField(),
    state=serializers.CharField(),
    authorization_url=serializers.CharField(allow_null=True),
    expires_in_seconds=serializers.IntegerField())


class BrokerConnectView(APIView):
    """Initiate a broker connection flow."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Brokers"],
        summary="Initiate broker connection",
        request=BrokerConnectSerializer,
        responses={200: BROKER_CONNECTION},
    )
    def post(self, request):
        organization, include_unscoped = resolve_organization_scope(request)
        serializer = BrokerConnectSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        result = services.initiate_broker_connection(
            user=request.user,
            broker_code=data["broker_code"],
            account_id=data.get("account_id"),
            account_alias=data.get("account_alias", ""),
            broker_client_id=data.get("broker_client_id", ""),
            organization=organization,
            include_unscoped=include_unscoped,
            standalone_only=_standalone_only(request, organization),
            request=request,
            ip_address=_client_ip(request),
        )
        return success_response(
            data=result,
            message="Broker connection initiated.",
        )


@method_decorator(sensitive_post_parameters(), name="dispatch")
class BrokerCredentialsConnectView(APIView):
    """Verify and connect a CREDENTIALS-mode broker (e.g. DhanHQ) directly."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Brokers"],
        summary="Connect or reconnect a credentials-based broker account",
        request=BrokerCredentialsConnectSerializer,
        responses={200: UserBrokerAccountSerializer},
    )
    def post(self, request):
        organization, include_unscoped = resolve_organization_scope(request)
        serializer = BrokerCredentialsConnectSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        code = data["broker_code"].strip().upper()
        personal = code in {"SHOONYA", "ANGELONE", "ALICEBLUE"}
        if (personal or code == "GROWW") and (
            not settings.DEBUG
            or settings.SETTINGS_MODULE != "config.settings.dev"
            or request.META.get("REMOTE_ADDR") not in {"127.0.0.1", "::1"}
            or urlsplit("//" + request.get_host()).hostname not in {"127.0.0.1", "::1", "localhost"}
            or request.META.get("HTTP_X_FORWARDED_FOR")
        ):
            raise PermissionDeniedError(
                message="Personal broker setup is available only in local development.",
                code=f"{code}_PERSONAL_LOCAL_ONLY",
            )
        if code == "ANGELONE" and not cache.add(f"angelone-login:{request.user.pk}", 1, timeout=5):
            raise Throttled(wait=5)
        personal_fields = {
            "SHOONYA": ("api_key", "api_secret", "request_token"),
            "ALICEBLUE": ("api_key", "api_secret", "request_token"),
            "ANGELONE": ("api_key", "broker_pin", "otp_code"),
        }
        account = services.connect_with_credentials(
            user=request.user,
            broker_code=data["broker_code"],
            access_token=data.get("access_token", ""),
            personal_oauth=(
                {field: data[field] for field in personal_fields[code]}
                if personal else None
            ),
            account_id=data.get("account_id"),
            account_alias=data.get("account_alias", ""),
            broker_client_id=data.get("broker_client_id", ""),
            organization=organization,
            include_unscoped=include_unscoped,
            standalone_only=_standalone_only(request, organization),
            ip_address=_client_ip(request),
        )
        message = (
            "Broker account reconnected successfully."
            if getattr(account, "_was_reconnect", False)
            else "Broker account connected successfully."
        )
        return success_response(
            data=UserBrokerAccountSerializer(account).data,
            message=message,
        )


class ZerodhaSetupView(APIView):
    """Return Zerodha setup instructions, trusted callback URL, and saved accounts."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Brokers"],
        summary="Get Zerodha setup status and trusted callback URL",
        responses={200: schema.success("ZerodhaSetup",
            broker=BrokerSerializer(allow_null=True),
            accounts=UserBrokerAccountSerializer(many=True),
            selected_account=UserBrokerAccountSerializer(allow_null=True),
            callback_url=serializers.CharField(),
            callback_url_configured=serializers.BooleanField(),
            callback_url_error=serializers.CharField(allow_null=True),
            developer_portal_url=serializers.CharField(),
            docs_url=serializers.CharField())},
    )
    def get(self, request):
        organization, include_unscoped = resolve_organization_scope(request)
        raw_account_id = request.query_params.get("account_id")
        account_id: int | None = None
        if raw_account_id is not None and str(raw_account_id).strip() != "":
            try:
                account_id = int(str(raw_account_id).strip())
                if account_id <= 0:
                    raise ValueError
            except ValueError as exc:
                raise ValidationError(
                    message="account_id must be a positive integer.",
                    code="INVALID_ACCOUNT_ID",
                ) from exc

        setup = services.get_zerodha_setup_info(
            user=request.user,
            request=request,
            account_id=account_id,
            organization=organization,
            include_unscoped=include_unscoped,
            standalone_only=_standalone_only(request, organization),
        )
        broker = setup["broker"]
        selected = setup["selected_account"]
        return success_response(
            data={
                "broker": BrokerSerializer(broker).data if broker is not None else None,
                "callback_url": setup["callback_url"],
                "callback_url_configured": setup["callback_url_configured"],
                "callback_url_error": setup["callback_url_error"],
                "developer_portal_url": setup["developer_portal_url"],
                "docs_url": setup["docs_url"],
                "accounts": UserBrokerAccountSerializer(
                    setup["accounts"], many=True
                ).data,
                "selected_account": (
                    UserBrokerAccountSerializer(selected).data
                    if selected is not None
                    else None
                ),
            }
        )


ZERODHA_SAVED = schema.success("ZerodhaCredentialsSaved",
    account=UserBrokerAccountSerializer(),
    callback_url=serializers.CharField(),
    credentials_preserved=serializers.BooleanField())


class ZerodhaCredentialsView(APIView):
    """Save or update per-user Kite Connect API Key and Secret on a broker account."""

    permission_classes = [IsVerifiedUser]

    def _save(self, request, *, account_id: int | None = None):
        organization, include_unscoped = resolve_organization_scope(request)
        serializer = ZerodhaCredentialsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        target_account_id = account_id if account_id is not None else data.get("account_id")
        account = services.save_zerodha_credentials(
            user=request.user,
            api_key=data["api_key"],
            api_secret=data["api_secret"],
            account_id=target_account_id,
            account_alias=data.get("account_alias", ""),
            broker_client_id=data.get("broker_client_id", ""),
            organization=organization,
            include_unscoped=include_unscoped,
            standalone_only=_standalone_only(request, organization),
            ip_address=_client_ip(request),
        )
        callback_url = ""
        try:
            from integrations.brokers.zerodha import ZerodhaBrokerAdapter

            callback_url = ZerodhaBrokerAdapter.get_trusted_callback_url(
                request=request, configuration=account.broker.configuration
            )
        except Exception:
            callback_url = ""
        preserved = bool(getattr(account, "_credentials_preserved", False))
        return success_response(
            data={
                "account": UserBrokerAccountSerializer(account).data,
                "callback_url": callback_url,
                "credentials_preserved": preserved,
            },
            message=(
                "Existing Zerodha credentials preserved and broker details saved."
                if preserved
                else "Zerodha credentials saved securely."
            ),
        )

    @extend_schema(
        tags=["Brokers"],
        summary="Save per-user Zerodha Kite Connect credentials",
        request=ZerodhaCredentialsSerializer,
        responses={200: ZERODHA_SAVED},
    )
    def post(self, request, account_id: int | None = None):
        return self._save(request, account_id=account_id)

    @extend_schema(
        tags=["Brokers"],
        summary="Replace per-user Zerodha Kite Connect credentials",
        request=ZerodhaCredentialsSerializer,
        responses={200: ZERODHA_SAVED},
    )
    def put(self, request, account_id: int | None = None):
        return self._save(request, account_id=account_id)

    @extend_schema(
        tags=["Brokers"],
        summary="Partially replace per-user Zerodha Kite Connect credentials",
        request=ZerodhaCredentialsSerializer,
        responses={200: ZERODHA_SAVED},
    )
    def patch(self, request, account_id: int | None = None):
        return self._save(request, account_id=account_id)


class BrokerCallbackView(APIView):
    """Complete broker authentication callback and store encrypted tokens."""

    permission_classes = [IsVerifiedUser]

    def _complete(self, request, data: dict):
        account = services.complete_broker_callback(
            user=request.user,
            broker_code=data.get("broker_code", ""),
            state=data.get("state", ""),
            request_token=data.get("request_token", ""),
            client_id=data.get("client_id", ""),
            account_alias=data.get("account_alias", ""),
            callback_status=data.get("status", ""),
            action=data.get("action", ""),
            error=data.get("error", ""),
            error_message=data.get("error_description") or data.get("message", ""),
            organization=_request_organization(request),
            ip_address=_client_ip(request),
        )
        message = (
            "Broker account reconnected successfully."
            if getattr(account, "_was_reconnect", False)
            else "Broker account connected successfully."
        )
        return success_response(
            data=UserBrokerAccountSerializer(account).data,
            message=message,
        )

    @extend_schema(
        tags=["Brokers"],
        summary="Complete broker OAuth/token callback",
        parameters=[BrokerCallbackSerializer],
        responses={200: UserBrokerAccountSerializer},
    )
    def get(self, request):
        serializer = BrokerCallbackSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        return self._complete(request, serializer.validated_data)

    @extend_schema(
        tags=["Brokers"],
        summary="Complete broker postback callback",
        request=BrokerCallbackSerializer,
        responses={200: UserBrokerAccountSerializer},
    )
    def post(self, request):
        serializer = BrokerCallbackSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return self._complete(request, serializer.validated_data)


class HostedBrokerCallbackView(APIView):
    """Swap provider query credentials for an opaque receipt before rendering."""
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        operation_id="brokers_hosted_callback",
        responses={303: None, (400, "text/plain"): str},
    )
    def get(self, request, provider):
        code = provider.upper()
        adapter = HOSTED_ADAPTERS.get(code)
        states = request.query_params.getlist("state")
        state = states[0] if len(states) == 1 else ""
        payload = (
            cache.get(f"{services.STATE_CACHE_PREFIX}{state}")
            if re.fullmatch(r"[A-Za-z0-9_-]{43}", state) else None
        )
        response = HttpResponse(
            "Broker authorization invalid or expired. Return to WiseInvestor to restart.",
            status=400, content_type="text/plain",
        )
        if adapter and adapter.is_configured() and isinstance(payload, dict) and payload.get("broker_code") == code:
            credentials = request.query_params.getlist(adapter.callback_field)
            status_text = request.query_params.get("status", "").lower()
            if request.query_params.get("error") or status_text in {"error", "failed", "cancelled", "canceled"}:
                params = {"state": state, "broker_code": code, "status": "cancelled"}
            elif len(credentials) == 1:
                try:
                    receipt = issue_receipt(state=state, credential=credentials[0].strip())
                except ValidationError:
                    params = {}
                else:
                    params = {"state": state, "broker_code": code, "request_token": receipt}
            else:
                params = {}
            if params:
                response = HttpResponse(status=303)
                response["Location"] = f"{reverse('brokers:broker-callback-relay')}?{urlencode(params)}"
        response["Cache-Control"] = "no-store"
        response["Referrer-Policy"] = "no-referrer"
        return response


class BrokerCallbackRelayView(APIView):
    """Public HTML relay for browser-based broker authorization redirects.

    Kite Connect redirects external browsers to the registered HTTP(S) redirect
    URL without WiseInvestor JWT headers. When configured as
    ``/api/v1/brokers/callback/relay/``, this view renders a non-cached,
    no-referrer relay page with a ``wiseinvestor://broker-callback`` deep link
    and copyable callback URL/request_token so the authenticated app can finish
    exchange via ``BrokerCallbackView``. A signed, one-time app-wide instrument
    authorization state is instead exchanged server-side and never relayed to
    the browser.
    """

    authentication_classes = []
    permission_classes = [AllowAny]

    def dispatch(self, request, *args, **kwargs):
        # Keep the portal session user before the anonymous DRF relay runs.
        if request.method == "GET" and request.GET.get("state", "").startswith("v55-"):
            from apps.recommendations.v55.portal import kite_return
            return kite_return(request)
        return super().dispatch(request, *args, **kwargs)

    @extend_schema(
        tags=["Brokers"],
        summary="Public stateless HTML relay for browser broker OAuth callbacks",
        responses={200: {"type": "string"}},
    )
    def get(self, request):
        allowed_keys = (
            "status",
            "action",
            "request_token",
            "token",
            "state",
            "broker_code",
            "client_id",
            "user_id",
            "error",
            "error_description",
            "message",
        )
        relay_params: dict[str, str] = {}
        for key in allowed_keys:
            val = request.query_params.get(key)
            if val is not None and str(val).strip():
                relay_params[key] = str(val).strip()

        cb_status = relay_params.get("status", "").lower()
        cb_action = relay_params.get("action", "").lower()
        cb_error = (
            relay_params.get("error", "")
            or relay_params.get("error_description", "")
            or relay_params.get("message", "")
        )
        request_token = (
            relay_params.get("request_token") or relay_params.get("token") or ""
        )
        state = relay_params.get("state", "")
        if state.startswith("wi_instrument_sync:"):
            return self._complete_instrument_authorization(
                request,
                state=state,
                request_token=request_token,
                cancelled=cb_status in {"cancelled", "canceled"} or cb_action == "cancel",
                has_error=bool(cb_error) or cb_status in {"error", "failed", "failure"},
            )

        is_cancelled = (
            cb_status in {"cancelled", "canceled"}
            or cb_action == "cancel"
            or cb_error.lower() in {"access_denied", "cancelled", "canceled"}
        )
        has_error = bool(cb_error) or cb_status in {"error", "failed", "failure"}

        query_string = urlencode(relay_params)
        callback_url = request.build_absolute_uri(request.path + (f"?{query_string}" if query_string else ""))

        if is_cancelled:
            heading = "Broker Authorization Cancelled"
            subtitle = (
                "Authorization was cancelled at the broker. Return to WiseInvestor "
                "to restart or close the connection dialog."
            )
            badge = "CANCELLED"
        elif has_error:
            heading = "Broker Authorization Declined"
            subtitle = (
                "The broker returned an authorization error. Return to WiseInvestor "
                "to review the error and try again."
            )
            badge = "ERROR"
        elif request_token:
            heading = "Return to WiseInvestor to Complete Connection"
            subtitle = (
                "On the web, copy the callback and return to WiseInvestor. "
                "Paste it into the callback field and select Verify Callback. Keep this link private."
            )
            badge = "READY"
        else:
            heading = "Callback Parameters Incomplete"
            subtitle = (
                "No request_token or status parameter was included. Return to "
                "WiseInvestor and restart the broker connection."
            )
            badge = "INCOMPLETE"

        escaped_callback_url = escape(callback_url)
        escaped_token = escape(request_token)

        token_block = ""
        if request_token:
            token_block = (
                '<div class="field">'
                '<label for="wi-token">Request Token (optional manual fallback)</label>'
                f'<input id="wi-token" type="text" readonly value="{escaped_token}" />'
                '<button type="button" class="secondary" data-copy-target="wi-token">Copy Token</button>'
                "</div>"
            )

        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <meta name="referrer" content="no-referrer" />
  <title>{escape(heading)} - WiseInvestor</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #111918; color: #f0f7f4; margin: 0; padding: 24px; display: flex; align-items: center; justify-content: center; min-height: 100vh; box-sizing: border-box; }}
    .card {{ background: #1b2826; border: 1px solid #344b43; border-radius: 12px; max-width: 560px; width: 100%; padding: 24px; box-sizing: border-box; }}
    .badge {{ display: inline-block; font-size: 12px; font-weight: 700; letter-spacing: 0.06em; padding: 4px 10px; border-radius: 999px; background: #123d35; color: #78dace; margin-bottom: 12px; }}
    h1 {{ font-size: 20px; margin: 0 0 8px 0; color: #f0f7f4; }}
    p {{ font-size: 14px; line-height: 1.5; color: #b7ccc4; margin: 0 0 18px 0; }}
    .btn {{ display: inline-block; background: #78dace; color: #172522; text-decoration: none; font-weight: 600; font-size: 14px; padding: 10px 16px; border-radius: 8px; border: none; cursor: pointer; margin-bottom: 16px; }}
    .field {{ margin-top: 12px; }}
    label {{ display: block; font-size: 12px; color: #a6bfb5; margin-bottom: 6px; }}
    input {{ width: 100%; box-sizing: border-box; background: #111918; color: #f0f7f4; border: 1px solid #496257; border-radius: 8px; padding: 10px; font-family: monospace; font-size: 12px; margin-bottom: 8px; }}
    button.secondary {{ background: #344b43; color: #f0f7f4; border: 1px solid #496257; border-radius: 8px; padding: 8px 14px; font-size: 13px; cursor: pointer; }}
    .note {{ font-size: 12px; color: #a6bfb5; margin-top: 16px; }}
    .return-actions {{ display:flex; gap:12px; align-items:center; flex-wrap:wrap; margin-top:18px; }}
    .return-actions .btn {{ margin-bottom:0; }}
    .tone-warning {{ color:#ffe1a8; background:#4a3320; }}
    .btn:focus-visible {{ outline:2px solid #bdf1e5; outline-offset:3px; }}
  </style>
</head>
<body>
  <main class="card">
    <span class="badge{"" if badge == "READY" else " tone-warning"}">{escape(badge)}</span>
    <h1>{escape(heading)}</h1>
    <p>{escape(subtitle)}</p>
    <div class="field">
      <label for="wi-callback-url">Callback URL</label>
      <input id="wi-callback-url" type="text" readonly value="{escaped_callback_url}" />
      <button type="button" class="btn" data-copy-target="wi-callback-url">Copy Callback URL</button>
    </div>
    <p role="status" id="wi-status"></p>
    {token_block}
    <div class="return-actions"><button type="button" id="wi-return" class="btn">Back to WiseInvestor</button></div>
    <p class="note" id="wi-return-status" role="status">After copying the callback, return to your original WiseInvestor setup tab to finish verification.</p>
    <p class="note">Security notice: close this browser tab once WiseInvestor confirms your broker connection.</p>
  </main>
  <script>
    document.getElementById('wi-return').addEventListener('click', function() {{
      const status = document.getElementById('wi-return-status');
      status.textContent = 'If this tab stays open, switch to your original WiseInvestor tab. No new tab was opened.';
      try {{
        if (window.opener && !window.opener.closed) window.opener.focus();
      }} catch (_) {{}}
      try {{ window.close(); }} catch (_) {{}}
    }});
    document.querySelectorAll('[data-copy-target]').forEach(function(btn) {{
      btn.addEventListener('click', async function() {{
        const el = document.getElementById(btn.dataset.copyTarget);
        const status = document.getElementById('wi-status');
        el.focus();
        el.select();
        status.textContent = 'Copyingâ€¦';
        let copied = false;
        try {{
          await navigator.clipboard.writeText(el.value);
          copied = true;
        }} catch (error) {{
          try {{ copied = document.execCommand('copy'); }} catch (_) {{}}
        }}
        if (!copied) {{
          el.focus();
          el.select();
          status.textContent = 'Copy blocked. The text is selected. Press Ctrl+C (Mac: Ã¢Å’ËœC), then paste in WiseInvestor.';
          return;
        }}
        status.textContent = (el.id === 'wi-token' ? 'Token copied.' : 'Callback URL copied.') +
          ' Switch to WiseInvestor, paste into the callback field and select Verify Callback.';
      }});
    }});
  </script>
</body>
</html>
"""
        response = HttpResponse(html, content_type="text/html; charset=utf-8", status=200)
        response["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response["Pragma"] = "no-cache"
        response["Referrer-Policy"] = "no-referrer"
        response["X-Content-Type-Options"] = "nosniff"
        response["X-Frame-Options"] = "DENY"
        response["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'"
        )
        return response

    @staticmethod
    def _complete_instrument_authorization(
        request, *, state: str, request_token: str, cancelled: bool, has_error: bool
    ):
        from apps.instruments.zerodha_sync import (
            cancel_zerodha_instrument_authorization,
            complete_zerodha_instrument_authorization,
        )

        if cancelled or has_error or not request_token:
            try:
                cancel_zerodha_instrument_authorization(state)
            except BrokerIntegrationError as exc:
                message = exc.message
            else:
                message = "Zerodha authorization was cancelled. Start login again to retry."
            success = False
            status_code = 400
            expires_at = None
        else:
            try:
                sync_state = complete_zerodha_instrument_authorization(
                    state=state, request_token=request_token
                )
            except BrokerIntegrationError as exc:
                message = exc.message
                success = False
                status_code = 400
                expires_at = None
            else:
                message = (
                    "App-wide Zerodha login is ready. Return to the Super Admin "
                    "instrument master and run the sync."
                )
                success = True
                status_code = 200
                expires_at = sync_state.token_expires_at

        response = render(
            request,
            "superadmin/instruments/zerodha_callback.html",
            {
                "success": success,
                "message": message,
                "expires_at": expires_at,
                "instrument_master_url": reverse("superadmin:instrument_list"),
            },
            status=status_code,
        )
        response["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response["Pragma"] = "no-cache"
        response["Referrer-Policy"] = "no-referrer"
        response["X-Content-Type-Options"] = "nosniff"
        response["X-Frame-Options"] = "DENY"
        response["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; "
            "frame-ancestors 'none'"
        )
        return response


class UserBrokerAccountListView(APIView):
    """List connected broker accounts owned by the authenticated user."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Brokers"],
        summary="List connected broker accounts",
        responses={200: UserBrokerAccountSerializer(many=True)},
    )
    def get(self, request):
        org, include_unscoped = resolve_organization_scope(request)
        accounts = services.list_accounts_for_user(
            request.user,
            organization=org,
            include_unscoped=include_unscoped,
            standalone_only=_standalone_only(request, org),
        )
        return success_response(
            data=UserBrokerAccountSerializer(accounts, many=True, context={"request": request, "manual_review_organization_id": getattr(org, "pk", None)}).data
        )


class UserBrokerAccountDetailView(APIView):
    """Inspect, update settings, or disconnect a broker account."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Brokers"],
        summary="Get connected broker account details",
        responses={200: UserBrokerAccountSerializer},
    )
    def get(self, request, account_id: int):
        org, include_unscoped = resolve_organization_scope(request)
        account = services.get_account_for_user(
            request.user,
            account_id,
            organization=org,
            include_unscoped=include_unscoped,
            standalone_only=_standalone_only(request, org),
        )
        services.refresh_account_session_status(account)
        return success_response(data=UserBrokerAccountSerializer(account, context={"request": request, "manual_review_organization_id": getattr(org, "pk", None)}).data)

    @extend_schema(
        tags=["Brokers"],
        summary="Update broker account settings",
        request=BrokerAccountSettingsSerializer,
        responses={200: UserBrokerAccountSerializer},
    )
    def patch(self, request, account_id: int):
        serializer = BrokerAccountSettingsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        org, include_unscoped = resolve_organization_scope(request)
        account = services.update_broker_account_settings(
            user=request.user,
            account_id=account_id,
            organization=org,
            include_unscoped=include_unscoped,
            standalone_only=_standalone_only(request, org),
            account_alias=serializer.validated_data.get("account_alias"),
            sync_enabled=serializer.validated_data.get("sync_enabled"),
            is_primary=serializer.validated_data.get("is_primary"),
            ip_address=_client_ip(request),
        )
        return success_response(
            data=UserBrokerAccountSerializer(account).data,
            message="Broker account settings updated.",
        )

    @extend_schema(
        tags=["Brokers"],
        summary="Disconnect a broker account or hide an already disconnected link",
        parameters=[
            OpenApiParameter(
                "remove", str, description="Set to 1 to remove a disconnected broker link."
            ),
        ],
        responses={200: schema.success("BrokerDisconnect", UserBrokerAccountSerializer())},
    )
    def delete(self, request, account_id: int):
        org, include_unscoped = resolve_organization_scope(request)
        remove = request.query_params.get("remove") == "1"
        operation = (
            services.remove_disconnected_broker_account
            if remove else services.disconnect_broker_account
        )
        account = operation(
            user=request.user,
            account_id=account_id,
            organization=org,
            include_unscoped=include_unscoped,
            standalone_only=_standalone_only(request, org),
            ip_address=_client_ip(request),
        )
        return success_response(
            data=UserBrokerAccountSerializer(account).data,
            message="Broker account removed." if remove else "Broker account disconnected.",
            status_code=status.HTTP_200_OK,
        )


class UserBrokerAccountSyncView(APIView):
    """Read a fresh broker snapshot and update the account sync status."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Brokers"], summary="Sync broker account snapshot",
        request=None,
        responses={200: schema.success("BrokerSync",
            account_id=serializers.IntegerField(),
            broker_code=serializers.CharField(),
            broker_name=serializers.CharField(),
            read_only=serializers.BooleanField(),
            funds=serializers.DictField(),
            holdings_count=serializers.IntegerField(),
            positions_count=serializers.IntegerField(),
            synced_at=serializers.DateTimeField())},
    )
    def post(self, request, account_id: int):
        org, include_unscoped = resolve_organization_scope(request)
        result = services.sync_broker_account(
            user=request.user,
            account_id=account_id,
            organization=org,
            include_unscoped=include_unscoped,
            standalone_only=_standalone_only(request, org),
            ip_address=_client_ip(request),
        )
        return success_response(
            data=result,
            message="Broker account synced.",
        )


class UserBrokerAccountReconnectView(APIView):
    """Start a fresh authorization flow for an existing broker account."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Brokers"], summary="Reconnect broker account",
        request=None,
        responses={200: BROKER_CONNECTION},
    )
    def post(self, request, account_id: int):
        org, include_unscoped = resolve_organization_scope(request)
        account = services.get_account_for_user(
            request.user,
            account_id,
            organization=org,
            include_unscoped=include_unscoped,
            standalone_only=_standalone_only(request, org),
        )
        result = services.initiate_broker_connection(
            user=request.user,
            broker_code=account.broker.broker_code,
            account_id=account.id,
            account_alias=account.account_alias,
            broker_client_id=account.broker_client_id,
            organization=org,
            include_unscoped=include_unscoped,
            standalone_only=_standalone_only(request, org),
            reconnect_account=account,
            request=request,
            ip_address=_client_ip(request),
        )
        return success_response(
            data=result,
            message="Broker reconnect initiated.",
        )


class UserBrokerAccountEventsView(APIView):
    """List the audit trail for one broker account."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Brokers"],
        summary="List broker account audit events",
        responses={200: BrokerConnectionEventSerializer(many=True)},
    )
    def get(self, request, account_id: int):
        org, include_unscoped = resolve_organization_scope(request)
        events = services.list_account_events(
            user=request.user,
            account_id=account_id,
            organization=org,
            include_unscoped=include_unscoped,
            standalone_only=_standalone_only(request, org),
        )
        return success_response(
            data=BrokerConnectionEventSerializer(events, many=True).data
        )


class UpstoxRegisteredIpView(APIView):
    """Compare the assigned IP to Upstox's registration, not to actual order egress."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Brokers"], summary="Check the registered Upstox static IP",
        responses={200: schema.success("RegisteredIp",
            result=serializers.CharField())},
    )
    def get(self, request, account_id: int):
        org, include_unscoped = resolve_organization_scope(request)
        account = services.get_account_for_user(
            request.user,
            account_id,
            organization=org,
            include_unscoped=include_unscoped,
            standalone_only=_standalone_only(request, org),
        )
        if account.broker.broker_code != "UPSTOX":
            raise ValidationError(message="This check is only available for Upstox.")
        endpoint = assigned_egress_endpoint(account)
        if not account.is_usable:
            result = "reconnect"
        elif not endpoint:
            result = "not_assigned"
        elif not account.broker.is_available_for_connection:
            result = "unavailable"
        else:
            adapter = BrokerAdapterFactory.get_adapter_for_account(account)
            try:
                result = adapter.check_registered_ip(str(endpoint.public_ip))
            except BrokerSessionExpiredError:
                result = "reconnect"
            except BrokerIntegrationError:
                result = "unavailable"
        response = success_response(data={"result": result})
        response["Cache-Control"] = "private, no-store"
        return response


class UserBrokerAccountFundsView(APIView):
    """Fetch available cash and margin balances from the broker adapter."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Brokers"], summary="Fetch broker account funds",
        responses={200: schema.success("AccountFunds",
            account_id=serializers.IntegerField(),
            broker_code=serializers.CharField(),
            available_cash=serializers.CharField(),
            utilized_margin=serializers.CharField(),
            total_balance=serializers.CharField(),
            collateral=serializers.CharField(),
            currency=serializers.CharField())},
    )
    def get(self, request, account_id: int):
        org, include_unscoped = resolve_organization_scope(request)
        account = services.get_account_for_user(
            request.user,
            account_id,
            organization=org,
            include_unscoped=include_unscoped,
            standalone_only=_standalone_only(request, org),
            require_connected=True,
        )
        services.refresh_account_session_status(account)
        if not account.is_usable:
            raise ValidationError(
                message="Broker session has expired. Reconnect before fetching funds.",
                code="BROKER_RECONNECT_REQUIRED",
            )
        adapter = BrokerAdapterFactory.get_adapter_for_account(account)
        try:
            funds = adapter.get_funds()
        except BrokerSessionExpiredError as exc:
            services.mark_account_session_expired(
                account,
                reason="Broker session expired or was revoked. Reconnect to continue.",
                code="BROKER_RECONNECT_REQUIRED",
            )
            raise ValidationError(
                message="Broker session has expired. Reconnect before fetching funds.",
                code="BROKER_RECONNECT_REQUIRED",
            ) from exc
        except BrokerIntegrationError:
            raise
        except Exception as exc:  # noqa: BLE001 - normalize provider failures
            raise BrokerIntegrationError(
                message="Unable to fetch funds from the broker.",
                code="BROKER_FUNDS_FAILED",
            ) from exc
        return success_response(
            data={
                "account_id": account.id,
                "broker_code": account.broker.broker_code,
                "available_cash": str(funds.available_cash),
                "utilized_margin": str(funds.utilized_margin),
                "total_balance": str(funds.total_balance),
                "collateral": str(funds.collateral),
                "currency": funds.currency,
                "segments": funds.segments,
            }
        )


class BrokerAccountLimitView(APIView):
    """Expose the account allowance and current usage for the user's plan."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Brokers"],
        summary="Get broker account limit and usage",
        responses={200: BrokerAccountLimitSerializer},
    )
    def get(self, request):
        return success_response(
            data=services.get_account_limit(
                request.user, organization=_request_organization(request)
            )
        )


class AdminBrokerListCreateView(APIView):
    """Admin read-only view of all broker configurations in the active tenant."""

    permission_classes = [IsAdminRole]

    @extend_schema(
        tags=["Admin - Brokers"], summary="List all brokers (Admin)",
        responses={200: schema.success("BrokerCatalog", BrokerSerializer(many=True))},
    )
    def get(self, request):
        qs = Broker.objects.select_related("organization").all()
        org = getattr(request, "organization", None)
        if org is not None and not is_platform_super_admin(request.user):
            qs = qs.filter(organization=org)
        return success_response(data=BrokerSerializer(qs, many=True).data)
