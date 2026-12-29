"""Public enquiry intake and platform-private follow-up."""
from drf_spectacular.utils import extend_schema
from django.contrib import messages
from django.db import transaction
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View
from django.utils.cache import patch_cache_control
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from apps.audit.services import log_admin_action
from apps.organizations.models import OrganizationEnquiry
from apps.organizations.portal_utils import SuperAdminRequiredMixin, paginate_queryset
from common import api_schema as schema
from common.utilities import get_client_ip, success_response


class EnquiryThrottle(SimpleRateThrottle):
    scope = "organization_enquiry"
    rate = "5/hour"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class EnquirySerializer(serializers.ModelSerializer):
    # Keep legacy incomplete enquiry rows readable, but require all details for new requests.
    phone = serializers.CharField(max_length=40, required=True, allow_blank=False, trim_whitespace=True)
    requirements = serializers.CharField(max_length=2000, required=True, allow_blank=False, trim_whitespace=True)

    class Meta:
        model = OrganizationEnquiry
        fields = ("organization_name", "contact_name", "email", "phone", "requirements")


class PublicEnquiryView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [EnquiryThrottle]

    @extend_schema(
        request=EnquirySerializer,
        responses={201: schema.success("PublicEnquiry",
            received=serializers.BooleanField())},
    )
    def post(self, request):
        serializer = EnquirySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return success_response(data={"received": True}, message="Enquiry received.", status_code=status.HTTP_201_CREATED)


class SuperAdminEnquiryView(SuperAdminRequiredMixin, View):
    @staticmethod
    def _valid_key(key):
        return key.isascii() and key.isdecimal() and len(key) <= 18

    def get(self, request):
        confirmation = None
        confirmation_key = request.GET.get("confirm_delete")
        if confirmation_key is not None:
            if not self._valid_key(confirmation_key):
                return HttpResponseBadRequest("Invalid enquiry.")
            confirmation = get_object_or_404(OrganizationEnquiry, pk=int(confirmation_key))
            if confirmation.created_organization_id:
                return HttpResponse("This enquiry is linked to a created organization and must be retained.", status=409)
        page, _ = paginate_queryset(
            request, OrganizationEnquiry.objects.select_related("created_organization"), per_page=25,
        )
        response = render(request, "superadmin/organization_enquiries.html", {
            "active_nav": "enquiries", "page_title": "Organization Enquiries",
            "page_obj": page, "statuses": OrganizationEnquiry.Status.choices,
            "delete_confirmation": confirmation,
        })
        patch_cache_control(response, private=True, no_store=True)
        return response

    @transaction.atomic
    def post(self, request):
        key = request.POST.get("id", "")
        if not self._valid_key(key):
            return HttpResponseBadRequest("Invalid enquiry.")
        # Lock the same record as the conversion workflow; never remove linked tenants.
        row = get_object_or_404(OrganizationEnquiry.objects.select_for_update(), pk=int(key))
        action = request.POST.get("action", "status")
        if action == "delete":
            if request.POST.get("confirm_delete") != key:
                return HttpResponseBadRequest("Confirm deletion first.")
            if row.created_organization_id:
                return HttpResponse("This enquiry is linked to a created organization and must be retained.", status=409)
            row_id = row.pk
            old_status = row.status
            row.delete()
            # Deliberately do not keep deleted contact information in the audit log.
            log_admin_action(
                actor=request.user, action="ORGANIZATION_ENQUIRY_DELETED",
                entity_type="OrganizationEnquiry", entity_id=row_id,
                before_data={"status": old_status}, ip_address=get_client_ip(request),
            )
            messages.success(request, "Enquiry deleted. No organization was deleted.")
            return redirect("superadmin:enquiry_list")
        if action != "status":
            return HttpResponseBadRequest("Invalid enquiry action.")
        new_status = request.POST.get("status")
        if new_status not in OrganizationEnquiry.Status.values:
            return HttpResponseBadRequest("Invalid enquiry status.")
        if row.created_organization_id:
            messages.warning(request, "Converted enquiries must remain closed.")
            return redirect("superadmin:enquiry_list")
        if row.status == OrganizationEnquiry.Status.REJECTED and new_status not in (
            OrganizationEnquiry.Status.NEW, OrganizationEnquiry.Status.REJECTED,
        ):
            return HttpResponse("Reopen the rejected enquiry before changing its status.", status=409)
        if new_status != row.status:
            old_status = row.status
            row.status = new_status
            row.save(update_fields=["status"])
            log_admin_action(
                actor=request.user, action="ORGANIZATION_ENQUIRY_STATUS_CHANGED",
                entity_type="OrganizationEnquiry", entity_id=row.pk,
                before_data={"status": old_status}, after_data={"status": new_status},
                ip_address=get_client_ip(request),
            )
            messages.success(request, "Enquiry status updated.")
        return redirect("superadmin:enquiry_list")
