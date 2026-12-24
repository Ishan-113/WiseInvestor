"""Tenant-scoped analyst review and member strategy assignment."""
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.http import HttpResponseForbidden
from django.core.paginator import Paginator
from apps.accounts.models import Role
from apps.organizations.models import OrganizationMembership
from apps.organizations.researcher_views import _ResearcherWorkspaceBaseView
from apps.organizations.portal_utils import user_has_any_perm
from ..strategy_models import StrategyDefinition, StrategyAssignment, StrategyScan
from .service import publish_scan


class StrategyDesk(_ResearcherWorkspaceBaseView):
    required_permissions=("recommendations.view_recommendation", "recommendations.add_recommendation",
                          "organizations.change_organizationmembership")

    def get(self,request,organization_slug):
        strategies=StrategyDefinition.objects.filter(organization=self.organization).order_by("name")
        selected_code=request.GET.get("strategy","")
        selected=get_object_or_404(strategies,code=selected_code) if selected_code else None
        can_open_v55=bool(self.membership and self.membership.role.role_name == Role.RoleName.RESEARCH_ANALYST and user_has_any_perm(request.user,("recommendations.add_recommendation",),membership=self.membership))
        member_ids=StrategyAssignment.objects.filter(strategy__organization=self.organization,enabled=True).values_list("membership_id","strategy_id")
        assigned=set(member_ids)
        members=OrganizationMembership.objects.filter(organization=self.organization,is_active=True).select_related("user","role")
        page=Paginator(members,20).get_page(request.GET.get("members"))
        rows=[{"member":m,"strategies":[{"strategy":s,"assigned":(m.pk,s.pk) in assigned} for s in strategies]} for m in page]
        scan_query=StrategyScan.objects.filter(strategy__organization=self.organization)
        if selected:
            scan_query=scan_query.filter(strategy=selected)
        scans=Paginator(scan_query.select_related("strategy").order_by("-observed_at"),20).get_page(request.GET.get("page"))
        return render(request,"organization/recommendations/strategy_desk.html",{
            **self.get_context_data(),"active_nav":"org_strategy_desk","strategies":strategies,"scans":scans,"members":page,"rows":rows,
            "can_assign":self.is_org_admin and user_has_any_perm(request.user,("organizations.change_organizationmembership",),membership=self.membership),
            "clock":timezone.now(),"selected":selected,"can_open_v55":can_open_v55})

    def post(self,request,organization_slug):
        if request.POST.get("action")=="assign":
            if not self.is_org_admin or not user_has_any_perm(request.user,("organizations.change_organizationmembership",),membership=self.membership):
                return HttpResponseForbidden("Organization admin required.")
            strategy=get_object_or_404(StrategyDefinition,pk=request.POST.get("strategy"),organization=self.organization)
            member=get_object_or_404(OrganizationMembership,pk=request.POST.get("member"),organization=self.organization,is_active=True)
            # Assignment changes only; never enable the strategy from this form.
            wanted=request.POST.get("enabled")=="1"
            row,_=StrategyAssignment.objects.get_or_create(strategy=strategy,membership=member,defaults={"enabled":wanted})
            if row.enabled!=wanted:
                row.enabled=wanted
                row.save(update_fields=["enabled"])
            messages.success(request,"Strategy assignment saved.")
        elif request.POST.get("action")=="publish":
            if not user_has_any_perm(request.user,("recommendations.add_recommendation",),membership=self.membership):
                return HttpResponseForbidden("Analyst publication permission required.")
            scan=get_object_or_404(StrategyScan,pk=request.POST.get("scan"),strategy__organization=self.organization)
            try:
                publish_scan(scan,request.user)
                messages.success(request,"Research signal published. No order has been submitted.")
            except ValidationError as exc:
                messages.error(request,str(exc.message))
        else:
            return HttpResponseForbidden("Unsupported strategy action.")
        return redirect("org_portal:strategy_desk",organization_slug=organization_slug)
