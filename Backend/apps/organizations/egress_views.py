"""Manage static IP inventory in the organization portal; no proxy or broker calls."""

from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views import View

from apps.organizations.ip_allocation import clear_static_ip_request, pending_static_ip_requests
from apps.organizations.models import (
    OrganizationEgressAssignment,
    OrganizationEgressEndpoint,
    OrganizationMembership,
)
from apps.organizations.portal_utils import OrganizationPortalMixin
from apps.organizations.templatetags.privacy_mask import mask_email, mask_ip
from django.utils.cache import patch_cache_control


class EndpointForm(forms.ModelForm):
    class Meta:
        model = OrganizationEgressEndpoint
        fields = ("public_ip", "proxy_host")

    def validate_unique(self):
        # Let the database enforce exclusivity; do not disclose the owning organization.
        return None


class MemberChoice(forms.ModelChoiceField):
    def label_from_instance(self, membership):
        return f"{mask_email(membership.user.email)} (# {membership.pk})"


class EndpointChoice(forms.ModelChoiceField):
    def label_from_instance(self, endpoint):
        return f"{mask_ip(endpoint.public_ip)} (# {endpoint.pk})"


class AssignmentForm(forms.Form):
    endpoint = EndpointChoice(queryset=OrganizationEgressEndpoint.objects.none())
    membership = MemberChoice(queryset=OrganizationMembership.objects.none(), label="Member")

    def __init__(self, *args, organization, **kwargs):
        super().__init__(*args, **kwargs)
        active = OrganizationEgressAssignment.objects.filter(released_at__isnull=True)
        self.fields["endpoint"].queryset = OrganizationEgressEndpoint.objects.filter(
            organization=organization, is_active=True
        ).exclude(pk__in=active.values("endpoint_id")).order_by("public_ip")
        self.fields["membership"].queryset = OrganizationMembership.objects.filter(
            organization=organization, is_active=True, user__is_active=True
        ).exclude(signup_plan="FREE").exclude(pk__in=active.values("membership_id")).select_related("user").order_by("user__email")


class OrganizationEgressView(OrganizationPortalMixin, View):
    require_auth = True
    require_org_admin = True
    required_permissions = ("brokers.change_broker",)

    def assignments(self):
        return OrganizationEgressAssignment.objects.filter(
            endpoint__organization=self.organization, membership__organization=self.organization
        )

    def page(self, request, endpoint_form=None, assignment_form=None, status=200):
        if endpoint_form is not None:
            tab = "add"
        elif assignment_form is not None or request.GET.get("tab") == "users":
            tab = "users"
        else:
            tab = "add"
        if assignment_form is None:
            assignment_form = AssignmentForm(organization=self.organization)
            if request.method == "GET" and tab == "users":
                member = request.GET.get("member", "")
                if (member.isascii() and member.isdecimal() and len(member) <= 18
                        and assignment_form.fields["membership"].queryset.filter(pk=int(member)).exists()):
                    assignment_form.initial["membership"] = int(member)
        endpoints = OrganizationEgressEndpoint.objects.filter(
            organization=self.organization).order_by("public_ip","pk")
        assignments = self.assignments().select_related(
            "endpoint","membership__user").order_by("-assigned_at","-pk")
        page_obj = Paginator(assignments if tab == "users" else endpoints, 15).get_page(request.GET.get("page"))
        response = render(request, "organization/brokers/egress.html", {
            "egress_tab": tab,
            **self.get_context_data(),
            "active_nav": "org_brokers",
            "page_title": "Static IP",
            "endpoint_form": endpoint_form if endpoint_form is not None else EndpointForm(),
            "assignment_form": assignment_form,
            "pending_static_ip_requests": pending_static_ip_requests(self.organization),
            "endpoints": page_obj if tab == "add" else [],
            "assignments": page_obj if tab == "users" else [],
            "page_obj": page_obj,
            "query_string": "tab=" + tab,
        }, status=status)
        patch_cache_control(response, private=True, no_store=True)
        return response

    def get(self, request, organization_slug):
        return self.page(request)

    def post(self, request, organization_slug):
        action = request.POST.get("action")
        if action == "add_endpoint":
            form = EndpointForm(request.POST)
            if form.is_valid():
                try:
                    with transaction.atomic():
                        endpoint = form.save(commit=False)
                        endpoint.organization = self.organization
                        # Preserve the storage default without exposing routing settings.
                        endpoint.proxy_port = 443
                        endpoint.save()
                except IntegrityError:
                    form.add_error("public_ip", "This IP could not be added.")
                else:
                    messages.success(request, "Static IP added.")
                    return self.back()
            return self.page(request, endpoint_form=form, status=400)
        if action == "assign":
            form = AssignmentForm(request.POST, organization=self.organization)
            if form.is_valid():
                assignment = OrganizationEgressAssignment(
                    endpoint=form.cleaned_data["endpoint"],
                    membership=form.cleaned_data["membership"],
                    assigned_by=request.user,
                )
                try:
                    with transaction.atomic():
                        # Match automatic allocation's lock order.
                        assignment.membership = OrganizationMembership.objects.select_for_update().get(
                            pk=assignment.membership_id, organization=self.organization,
                        )
                        assignment.endpoint = OrganizationEgressEndpoint.objects.select_for_update().get(
                            pk=assignment.endpoint_id, organization=self.organization,
                        )
                        assignment.full_clean()
                        assignment.save()
                        clear_static_ip_request(assignment.membership_id)
                except (IntegrityError, ValidationError, OrganizationMembership.DoesNotExist,
                        OrganizationEgressEndpoint.DoesNotExist):
                    form.add_error(None, "The IP or member is no longer available for assignment.")
                else:
                    messages.success(request, "IP assigned to the member.")
                    return self.back("users")
            return self.page(request, assignment_form=form, status=400)
        if action == "release":
            assignment_id = request.POST.get("assignment_id", "")
            if not assignment_id.isascii() or not assignment_id.isdecimal() or len(assignment_id) > 18:
                return HttpResponseBadRequest("Invalid assignment.")
            assignment = get_object_or_404(self.assignments(), pk=int(assignment_id))
            count = self.assignments().filter(
                pk=assignment.pk, released_at__isnull=True
            ).update(released_at=timezone.now())
            if count:
                messages.success(request, "IP released. Assignment history is preserved.")
            return self.back("users")
        return HttpResponseBadRequest("Unknown action.")

    def back(self, tab="add"):
        response = redirect("org_portal:broker_egress", organization_slug=self.organization.slug)
        if tab == "users":
            response["Location"] += "?tab=users"
        return response
