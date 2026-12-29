"""Private local account-owner OAuth, separate from approved hosted Upstox."""
from drf_spectacular.utils import extend_schema, inline_serializer, PolymorphicProxySerializer
import hashlib
import json
import secrets
from urllib.parse import urlencode

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from rest_framework import serializers
from rest_framework.exceptions import NotFound, Throttled
from rest_framework.views import APIView

from apps.brokers import services
from apps.brokers.models import BrokerAuthSession, BrokerConnectionEvent, UserBrokerAccount
from apps.brokers.serializers import UserBrokerAccountSerializer
from apps.organizations.context import resolve_organization_scope
from common import api_schema as schema
from common.exceptions import PermissionDeniedError, ValidationError
from common.middleware import local_pilot_request
from common.permissions import IsVerifiedUser
from common.utilities import success_response
from integrations.brokers.upstox_personal import (
    LocalPersonalUpstoxAdapter, MARKER, ORIGIN, REDIRECT, is_personal_upstox,
    pilot_denied, pilot_membership,
)

ATTEMPT_TTL=600


class PersonalCredentials(serializers.Serializer):
    broker_client_id=serializers.RegexField(r"\A[A-Za-z0-9_-]{1,100}\Z")
    api_key=serializers.RegexField(r"\A[!-~]{1,256}\Z",write_only=True)
    api_secret=serializers.RegexField(r"\A[!-~]{1,512}\Z",write_only=True)
    account_alias=serializers.CharField(max_length=100,allow_blank=True,required=False,default="")
    account_id=serializers.IntegerField(min_value=1,required=False)


class PersonalFinish(PersonalCredentials):
    attempt_id=serializers.RegexField(r"\A[A-Za-z0-9_-]{43}\Z",write_only=True)
    state=serializers.RegexField(r"\A[A-Za-z0-9_-]{43}\Z",write_only=True)
    code=serializers.RegexField(r"\A[A-Za-z0-9._~+/=-]{1,2048}\Z",write_only=True)


@sensitive_variables()
def exchange_code(user, org, data):
    return LocalPersonalUpstoxAdapter(owner_id=user.pk,organization_id=org.pk).authenticate(user,data)


@sensitive_variables()
def _fingerprint(member, broker, data):
    values=[member.pk,member.user_id,member.organization_id,broker.pk,REDIRECT]+[data.get(k) for k in ("broker_client_id","api_key","api_secret","account_alias","account_id")]
    return salted_hmac("wiseinvestor.upstox.personal.v1",json.dumps(values),algorithm="sha256").hexdigest()


def _existing_account(user, org, broker, data, *, lock=False):
    qs=UserBrokerAccount.objects.filter(user=user,organization=org,broker=broker)
    if lock: qs=qs.select_for_update()
    account=qs.filter(broker_client_id=data["broker_client_id"]).first()
    existing=qs.filter(metadata__personal_upstox_local=True).first()
    if account is not None and not is_personal_upstox(account):
        raise ValidationError(message="This ID is already linked through the hosted app. Personal setup never replaces it.",code="DUPLICATE_BROKER_ACCOUNT")
    if existing is not None and existing.pk != getattr(account,"pk",None):
        raise ValidationError(message="Only the original personal Upstox account may reconnect in this pilot.",code="DUPLICATE_BROKER_ACCOUNT")
    if data.get("account_id") is not None and getattr(account,"pk",None) != data["account_id"]:
        raise ValidationError(message="Select the original personal account in this workspace.",code="BROKER_IDENTITY_MISMATCH")
    return account


@method_decorator(sensitive_post_parameters(), name="dispatch")
class UpstoxPersonalView(APIView):
    permission_classes=[IsVerifiedUser]

    @extend_schema(
        request=schema.staged_request(PersonalCredentials, PersonalFinish),
        responses={200: PolymorphicProxySerializer(component_name="UpstoxStageResponse",
            serializers=[schema.success("UpstoxStartResult", inline_serializer(name="UpstoxStart", fields={
            "attempt_id": serializers.CharField(),
            "login_url": serializers.CharField(),
            "state": serializers.CharField(),
        })),
                         schema.success("UpstoxConnected", UserBrokerAccountSerializer())], resource_type_field_name=None)},
        description="Start with credentials. Finish with the same credentials plus attempt_id, state and code.",
    )
    @sensitive_variables()
    def post(self,request,stage):
        if stage not in {"start","finish"}: raise NotFound()
        if not local_pilot_request():
            raise PermissionDeniedError(message="Upstox personal setup requires a direct loopback request.",code="UPSTOX_PERSONAL_LOCAL_ONLY")
        org,_=resolve_organization_scope(request)
        member=pilot_membership(request.user.pk,getattr(org,"pk",None))
        if member is None:
            raise PermissionDeniedError(message="Upstox personal setup is not enabled for this active membership.",code="UPSTOX_PERSONAL_LOCAL_ONLY")
        broker=services.resolve_active_broker(request.user,"UPSTOX",organization=org,include_inactive=True)
        if broker is None or broker.organization_id != org.pk or not broker.is_public:
            raise PermissionDeniedError(message="Upstox personal setup is not available under this organization catalog.",code="UPSTOX_PERSONAL_LOCAL_ONLY")
        serializer=(PersonalCredentials if stage=="start" else PersonalFinish)(data=request.data)
        serializer.is_valid(raise_exception=True);data=serializer.validated_data
        account=_existing_account(request.user,org,broker,data)
        services._ensure_account_allowed(user=request.user,broker=broker,broker_client_id=data["broker_client_id"],reconnect_account=account)
        binding=_fingerprint(member,broker,data)
        if stage=="start":
            if not cache.add(f"upstox-personal:start:{member.pk}",1,timeout=3): raise Throttled(wait=3)
            attempt=secrets.token_urlsafe(32)
            cache.set(f"upstox-personal:{attempt}",binding,ATTEMPT_TTL)
            result={"attempt_id":attempt,"state":attempt,"login_url":ORIGIN+"/v2/login/authorization/dialog?"+urlencode({
                "response_type":"code","client_id":data["api_key"],"redirect_uri":REDIRECT,"state":attempt,
            })}
        else:
            attempt=data["attempt_id"];key=f"upstox-personal:{attempt}";expected=cache.get(key)
            if not constant_time_compare(data["state"],attempt) or not isinstance(expected,str) or not constant_time_compare(expected,binding) or not cache.add(key+":used",1,ATTEMPT_TTL):
                raise ValidationError(message="Start a fresh personal Upstox sign-in for the same app and workspace.",code="UPSTOX_PERSONAL_STATE_INVALID")
            cache.delete(key)
            auth=exchange_code(request.user,org,data)
            if auth.client_id != data["broker_client_id"] or not auth.access_token or not auth.expires_at or auth.expires_at <= timezone.now():
                raise ValidationError(message="Upstox returned a mismatched or expired account session.",code="BROKER_IDENTITY_MISMATCH")
            profile=LocalPersonalUpstoxAdapter(owner_id=request.user.pk,organization_id=org.pk,client_id=auth.client_id,access_token=auth.access_token).get_profile()
            with transaction.atomic():
                # Serializes the deliberately single-member pilot even if two fresh attempts overlap.
                from apps.organizations.models import OrganizationMembership
                locked=OrganizationMembership.objects.select_for_update().get(pk=member.pk)
                if locked.user_id != request.user.pk or locked.organization_id != org.pk or not pilot_membership(request.user.pk,org.pk):
                    raise pilot_denied()
                account=_existing_account(request.user,org,broker,data,lock=True)
                services._ensure_account_allowed(user=request.user,broker=broker,broker_client_id=auth.client_id,reconnect_account=account)
                if account is None:
                    account=UserBrokerAccount(user=request.user,organization=org,broker=broker,broker_client_id=auth.client_id,is_primary=not UserBrokerAccount.objects.filter(user=request.user,organization=org,is_connected=True).exists())
                reconnect=account.last_authenticated_at is not None
                account.metadata={**(account.metadata or {}),MARKER:True,"profile":{"user_id":profile.client_id,"user_name":profile.name[:200],"broker":"Upstox"}}
                account.api_key_encrypted="";account.api_secret_encrypted=""
                account.mark_connected(access_token=auth.access_token,refresh_token=None,expires_at=auth.expires_at,account_alias=data["account_alias"] or account.account_alias or "Personal Upstox")
                account.sync_enabled=False
                account.save()
                BrokerAuthSession.objects.create(user_broker_account=account,session_date=timezone.now().date(),authentication_status=BrokerAuthSession.AuthStatus.AUTHENTICATED,token_reference=hashlib.sha256(auth.access_token.encode()).hexdigest()[:24],expires_at=auth.expires_at)
                services._log_event(event_type=BrokerConnectionEvent.EventType.ACCOUNT_RECONNECTED if reconnect else BrokerConnectionEvent.EventType.ACCOUNT_CONNECTED,user=request.user,account=account,organization=org,detail={"broker_code":"UPSTOX","connection_mode":"LOCAL_PERSONAL_READ_ONLY"},ip_address=request.META.get("REMOTE_ADDR"))
            result=UserBrokerAccountSerializer(account).data
        response=success_response(data=result);response["Cache-Control"]="private, no-store";return response
