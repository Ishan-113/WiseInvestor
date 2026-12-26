"""Authenticated risk-control surfaces. Mutations are explicit POSTs only."""
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from django.contrib import messages
from django.core.paginator import Paginator
from django.http import HttpResponseBadRequest
from django.shortcuts import redirect, render, get_object_or_404
from django.views import View
from django.utils.cache import patch_cache_control
from rest_framework.views import APIView
from rest_framework.exceptions import ValidationError
from common import api_schema as schema
from common.permissions import IsVerifiedUser
from common.utilities import success_response
from .context import resolve_request_organization
from .models import Organization, OrganizationMembership, TradingPause
from .templatetags.privacy_mask import mask_email
from .portal_utils import OrganizationPortalMixin, SuperAdminRequiredMixin
from .risk_controls import PLATFORM, org_key, member_key, strategy_key, self_key, set_pause, state_for


def _no_store(response):
    patch_cache_control(response, private=True, no_store=True)
    return response


def _action(data):
    action = data.get("action")
    if action not in ("pause", "resume") or data.get("confirmation") != action.upper():
        raise ValueError("Explicit confirmation is required.")
    return action == "pause", data.get("reason")


PERSONAL_RISK = schema.success("PersonalRisk",
    self_paused=serializers.BooleanField(),
    platform_paused=serializers.BooleanField(),
    organization_paused=serializers.BooleanField(),
    admin_paused=serializers.BooleanField(),
    v55_paused=serializers.BooleanField())


class PersonalRiskControlView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        responses={200: PERSONAL_RISK},
    )
    def get(self, request):
        organization=resolve_request_organization(request, required=False)
        return _no_store(success_response(data=state_for(request.user, organization)))

    @extend_schema(
        request=inline_serializer(name="RiskControlChange", fields={
            "action": serializers.CharField(),
            "confirmation": serializers.CharField(),
            "reason": serializers.CharField(required=False),
        }),
        responses={200: PERSONAL_RISK},
    )
    def post(self, request):
        if set(request.data) - {"action","confirmation","reason"}:
            raise ValidationError("Only your own entry pause can be changed here.")
        organization=resolve_request_organization(request, required=False)
        try:
            active, reason=_action(request.data)
            set_pause(key=self_key(request.user.pk), active=active, reason=reason,
                actor=request.user, investor=request.user)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        return _no_store(success_response(data=state_for(request.user, organization)))


def _status_row(label, key, row, **kwargs):
    return {"label":label,"key":key,"active":bool(row and row.active),
            "reason":row.reason if row else "", "updated_at":row.updated_at if row else None, **kwargs}


class PlatformRiskControlView(SuperAdminRequiredMixin, View):
    def get(self, request):
        row=TradingPause.objects.filter(key=PLATFORM).first()
        organizations=Paginator(Organization.objects.filter(is_active=True).order_by("name","pk"),15).get_page(request.GET.get("page"))
        return _no_store(render(request,"superadmin/risk_controls.html",{
            "active_nav":"risk_controls","page_title":"Risk Controls",
            "controls":[_status_row("Platform-wide entries", PLATFORM, row, scope="platform")],
            "organizations":organizations, "page_obj":organizations,
        }))

    def post(self, request):
        if request.POST.get("scope")!="platform":
            return HttpResponseBadRequest("Invalid risk-control scope.")
        try:
            active,reason=_action(request.POST)
            set_pause(key=PLATFORM,active=active,reason=reason,actor=request.user)
        except ValueError as exc:
            messages.error(request,str(exc))
        else:
            messages.success(request,"Platform entry pause updated. Existing positions are unchanged.")
        return redirect("superadmin:risk_controls")


class OrganizationRiskControlView(OrganizationPortalMixin, View):
    require_org_admin=True

    def get(self, request, organization_slug):
        org=self.organization
        query=OrganizationMembership.objects.filter(organization=org,is_active=True).select_related("user").order_by("user_id")
        members=Paginator(query,15).get_page(request.GET.get("page"))
        keys=[PLATFORM,org_key(org.pk),strategy_key(org.pk),*[member_key(org.pk,m.user_id) for m in members]]
        rows={r.key:r for r in TradingPause.objects.filter(key__in=keys)}
        controls=[
            _status_row("All organization entries",org_key(org.pk),rows.get(org_key(org.pk)),scope="organization"),
            _status_row("V55 Long entries",strategy_key(org.pk),rows.get(strategy_key(org.pk)),scope="v55"),
        ]
        users=[_status_row(mask_email(m.user.email),member_key(org.pk,m.user_id),rows.get(member_key(org.pk,m.user_id)),
            scope="member",investor_id=m.user_id) for m in members]
        return _no_store(render(request,"organization/risk_controls.html",{
            **self.get_context_data(),"active_nav":"org_risk_controls","page_title":"Risk Controls",
            "controls":controls,"users":users,"page_obj":members,
            "platform_paused":bool(rows.get(PLATFORM) and rows[PLATFORM].active),
        }))

    def post(self, request, organization_slug):
        org=self.organization
        scope=request.POST.get("scope")
        investor=None
        if scope=="organization":
            key=org_key(org.pk)
        elif scope=="v55":
            key=strategy_key(org.pk)
        elif scope=="member":
            try: investor_id=int(request.POST.get("investor_id",""))
            except (TypeError, ValueError): return HttpResponseBadRequest("Invalid investor.")
            membership=get_object_or_404(OrganizationMembership,organization=org,user_id=investor_id,is_active=True)
            investor=membership.user
            key=member_key(org.pk,investor_id)
        else:
            return HttpResponseBadRequest("Invalid risk-control scope.")
        try:
            active,reason=_action(request.POST)
            set_pause(key=key,active=active,reason=reason,actor=request.user,organization=org,investor=investor)
        except ValueError as exc:
            messages.error(request,str(exc))
        else:
            messages.success(request,"Entry pause updated. Other scopes and existing positions are unchanged.")
        return redirect("org_portal:risk_controls",organization_slug=org.slug)
