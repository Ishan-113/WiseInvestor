"""Public enquiry intake and platform-private follow-up."""
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View
from django.utils.cache import patch_cache_control
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from apps.organizations.models import OrganizationEnquiry
from apps.organizations.portal_utils import SuperAdminRequiredMixin, paginate_queryset
from common.utilities import success_response


class EnquiryThrottle(SimpleRateThrottle):
    scope = "organization_enquiry"
    rate = "5/hour"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class EnquirySerializer(serializers.ModelSerializer):
    class Meta:
        model = OrganizationEnquiry
        fields = ("organization_name", "contact_name", "email", "phone", "requirements")


class PublicEnquiryView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [EnquiryThrottle]

    def post(self, request):
        serializer = EnquirySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return success_response(data={"received": True}, message="Enquiry received.", status_code=status.HTTP_201_CREATED)


class SuperAdminEnquiryView(SuperAdminRequiredMixin, View):
    def get(self, request):
        page, _ = paginate_queryset(request, OrganizationEnquiry.objects.all(), per_page=25)
        response = render(request, "superadmin/organization_enquiries.html", {
            "active_nav": "enquiries", "page_title": "Organization Enquiries",
            "page_obj": page, "statuses": OrganizationEnquiry.Status.choices,
        })
        patch_cache_control(response, private=True, no_store=True)
        return response

    def post(self, request):
        new_status = request.POST.get("status")
        if new_status not in OrganizationEnquiry.Status.values:
            return HttpResponseBadRequest("Invalid enquiry status.")
        key = request.POST.get("id", "")
        if not key.isascii() or not key.isdecimal() or len(key) > 18:
            return HttpResponseBadRequest("Invalid enquiry.")
        row = get_object_or_404(OrganizationEnquiry, pk=int(key))
        row.status = new_status
        row.save(update_fields=["status"])
        return redirect("superadmin:enquiry_list")
