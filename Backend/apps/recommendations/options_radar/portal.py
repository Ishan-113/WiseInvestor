"""Tenant-scoped analyst review and member strategy assignment."""
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.http import HttpResponseForbidden
from django.urls import reverse
from urllib.parse import urlencode
from django.core.paginator import Paginator
from apps.accounts.models import Role
from apps.organizations.models import OrganizationMembership
from apps.organizations.researcher_views import _ResearcherWorkspaceBaseView
from apps.organizations.portal_utils import user_has_any_perm
from ..strategy_models import StrategyDefinition, StrategyAssignment, StrategyScan, HybridResearchRun
from .service import publish_scan
from . import live_scan
from ..v55.portal import _analyst_kite_membership
from .paper_report import private_report_allowed, panel_context
from apps.executions.models import StrategyQuantityLimit
from apps.audit.models import AdminAuditLog


def _hybrid_review_url(slug, page=None):
    url = reverse("org_portal:hybrid_v55", kwargs={"organization_slug":slug})
    if page and page.isdecimal():
        url += "?" + urlencode({"signals_page": page})
    return url + "#hybrid-publication"


def hybrid_publish_ids(scans, clock):
    from ..hybrid_v55.publication import VERSION, SOURCE, current_candidate
    candidates = scans.filter(version=VERSION, source=SOURCE, result__confirmed=True,
                              status="candidate", expires_at__gt=clock).select_related("strategy")
    return {row.pk for row in candidates if current_candidate(row, clock)}


class StrategyDesk(_ResearcherWorkspaceBaseView):
    required_permissions=("recommendations.view_recommendation", "recommendations.add_recommendation",
                          "organizations.change_organizationmembership")

    def get(self,request,organization_slug):
        strategies=StrategyDefinition.objects.filter(organization=self.organization).order_by("name")
        selected_code=request.GET.get("strategy","")
        selected=get_object_or_404(strategies,code=selected_code) if selected_code else None
        show_paper = bool(selected and selected.code == "options-radar" and private_report_allowed(request))
        paper = panel_context(selected, request.GET.get("paper_page")) if show_paper else {}
        if request.GET.get("paper_panel") == "1":
            if not show_paper:
                return HttpResponseForbidden("Private paper report unavailable.")
            response=render(request,"organization/recommendations/radar_paper_panel.html",paper)
            response["Cache-Control"]="private, no-store"
            return response
        can_open_v55=bool(self.membership and self.membership.role.role_name == Role.RoleName.RESEARCH_ANALYST and user_has_any_perm(request.user,("recommendations.add_recommendation",),membership=self.membership))
        if can_open_v55 and selected_code=="v55-hybrid" and private_report_allowed(request):
            return redirect(_hybrid_review_url(organization_slug, request.GET.get("page")))
        limits=dict(StrategyQuantityLimit.objects.filter(organization=self.organization).values_list("strategy_code","max_quantity"))
        cap_choices={"v55-long":"V55 Long","research-recommendation":"Other recommendations"}
        cap_choices.update({s.code:s.name for s in strategies})
        quantity_rows=[{"code":code,"name":name,"quantity":limits.get(code)} for code,name in cap_choices.items()]
        member_ids=StrategyAssignment.objects.filter(strategy__organization=self.organization,enabled=True).values_list("membership_id","strategy_id")
        assigned=set(member_ids)
        members=OrganizationMembership.objects.filter(organization=self.organization,is_active=True).select_related("user","role")
        page=Paginator(members,20).get_page(request.GET.get("members"))
        rows=[{"member":m,"strategies":[{"strategy":s,"assigned":(m.pk,s.pk) in assigned} for s in strategies]} for m in page]
        scan_query=StrategyScan.objects.filter(strategy__organization=self.organization)
        if selected:
            scan_query=scan_query.filter(strategy=selected)
        clock=timezone.now()
        ordered_scans=scan_query.select_related("strategy").order_by("-observed_at")
        scans=Paginator(ordered_scans,20).get_page(request.GET.get("page"))
        latest=ordered_scans.first() if selected else None
        radar_live_controls = bool(selected and selected.code == "options-radar" and private_report_allowed(request) and _analyst_kite_membership(request.user, self.organization))
        radar_live = live_scan.read_state(self.organization.pk, live_scan.reader.now().date()) if radar_live_controls else None
        fresh_candidates=scan_query.filter(status="candidate",expires_at__gt=clock).count() if selected else 0
        fresh_published=scan_query.filter(status="published",expires_at__gt=clock).count() if selected else 0
        hybrid_configured=False
        hybrid_automatic=False
        publish_ids=set()
        if selected and selected.code=="v55-hybrid":
            from ..hybrid_v55.publication import VERSION as HY_VERSION, SOURCE as HY_SOURCE, auto_publication_enabled
            hybrid_configured=bool(selected.enabled and selected.version==HY_VERSION)
            hybrid_automatic=bool(hybrid_configured and auto_publication_enabled(self.organization))
            verified=scan_query.filter(version=HY_VERSION,source=HY_SOURCE,result__confirmed=True)
            publish_ids=hybrid_publish_ids(scan_query,clock) if hybrid_configured else set()
            fresh_candidates=len(publish_ids)
            fresh_published=verified.filter(status="published",published_by__isnull=False,published_at__isnull=False,expires_at__gt=clock).count() if hybrid_configured else 0

        show_hybrid_research=private_report_allowed(request) and (
            (can_open_v55 and any(s.code=="v55-hybrid" for s in strategies)) or
            (user_has_any_perm(request.user, ("recommendations.view_recommendation","recommendations.add_recommendation"),membership=self.membership)
             and HybridResearchRun.objects.filter(organization=self.organization,published=True).exists()))
        # A registered feed belongs to the scanner workspace when local access is permitted.
        directory_strategies=[s for s in strategies
            if not (s.code=="v55-hybrid" and show_hybrid_research)
            and not (s.code=="v55-long" and can_open_v55)]
        response=render(request,"organization/recommendations/strategy_desk.html",{
            **self.get_context_data(),"active_nav":"org_strategies" if can_open_v55 else "org_strategy_desk","strategies":strategies,"directory_strategies":directory_strategies,"scans":scans,"members":page,"rows":rows,
            "can_assign":self.is_org_admin and user_has_any_perm(request.user,("organizations.change_organizationmembership",),membership=self.membership),
            "clock":clock,"selected":selected,"can_open_v55":can_open_v55,
            "page_title":selected.name if selected else "Strategy desk", "latest":latest,
            "show_hybrid_research":show_hybrid_research,
            "fresh_candidates":fresh_candidates,"fresh_published":fresh_published,"hybrid_configured":hybrid_configured,"hybrid_automatic":hybrid_automatic,"hybrid_publish_ids":publish_ids, "show_paper":show_paper, "quantity_rows":quantity_rows,
            "radar_live_controls":radar_live_controls,"radar_live":radar_live,"radar_live_approved":live_scan.approved(self.organization), **paper})
        if show_paper or show_hybrid_research:
            response["Cache-Control"]="private, no-store"
        return response

    def post(self,request,organization_slug):
        if request.POST.get("action") in ("radar_start", "radar_stop"):
            if not private_report_allowed(request) or not _analyst_kite_membership(request.user, self.organization):
                return HttpResponseForbidden("Local verified analyst required.")
            get_object_or_404(StrategyDefinition, organization=self.organization, code="options-radar")
            error = (live_scan.start if request.POST["action"] == "radar_start" else live_scan.stop)(self.organization, request.user)
            if error:
                messages.error(request, error)
            return redirect(request.path + "?strategy=options-radar")
        if request.POST.get("action")=="quantity_limit":
            if not self.is_org_admin or not user_has_any_perm(request.user,("organizations.change_organizationmembership",),membership=self.membership):
                return HttpResponseForbidden("Organization admin required.")
            code=request.POST.get("strategy_code","")
            if code not in ("v55-long","research-recommendation") and not StrategyDefinition.objects.filter(organization=self.organization,code=code).exists():
                return HttpResponseForbidden("Invalid strategy.")
            try:
                amount=int(request.POST.get("max_quantity",""))
                if not 1<=amount<=100000: raise ValueError()
            except (ValueError,TypeError):
                messages.error(request,"Enter a positive whole quantity from 1 to 100,000.")
                return redirect("org_portal:strategy_desk",organization_slug=organization_slug)
            before=StrategyQuantityLimit.objects.filter(organization=self.organization,strategy_code=code).values_list("max_quantity",flat=True).first()
            StrategyQuantityLimit.objects.update_or_create(organization=self.organization,strategy_code=code,defaults={"max_quantity":amount})
            AdminAuditLog.objects.create(organization=self.organization,actor=request.user,action="STRATEGY_QUANTITY_LIMIT",
                entity_type="strategy_quantity_limit",entity_id=code,before_data={"max_quantity":before},after_data={"max_quantity":amount})
            messages.success(request,"Strategy entry quantity limit saved.")
        elif request.POST.get("action")=="assign":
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
            if scan.strategy.code=="v55-hybrid" and private_report_allowed(request) and _analyst_kite_membership(request.user,self.organization):
                return redirect(_hybrid_review_url(organization_slug))
        else:
            return HttpResponseForbidden("Unsupported strategy action.")
        return redirect("org_portal:strategy_desk",organization_slug=organization_slug)
