from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from datetime import date
from base64 import b64encode
from django.core.paginator import Paginator
from rest_framework.views import APIView
from rest_framework.exceptions import ValidationError, PermissionDenied
from common import api_schema as schema
from common.permissions import IsVerifiedUser, ORG_ADMIN_ROLES, is_platform_super_admin
from common.utilities import success_response
from apps.subscriptions.strategy_access import HasStrategyPlan
from apps.organizations.context import resolve_request_organization
from apps.organizations.models import OrganizationMembership
from . import v55
from apps.recommendations.options_radar.paper_report import private_report_allowed
from .pdf import performance_pdf


class StrategyPerformance(APIView):
    permission_classes=[IsVerifiedUser, HasStrategyPlan]

    @extend_schema(
        responses={200: schema.success("StrategyPerformance",
            backtest=serializers.DictField(required=False),
            forward=serializers.DictField(required=False),
            can_export_pdf=serializers.BooleanField(required=False),
            filename=serializers.CharField(required=False),
            pdf_base64=serializers.CharField(required=False))},
    )
    def get(self,request):
        org=resolve_request_organization(request,required=True)
        membership=OrganizationMembership.objects.filter(
            organization=org,organization__is_active=True,user=request.user,is_active=True
        ).select_related("role").first()
        if not membership:
            raise PermissionDenied("Active organization membership required.")
        can_export=membership.role.role_name in ORG_ADMIN_ROLES or is_platform_super_admin(request.user)
        export=request.query_params.get("export")
        if export is not None and not can_export:
            raise PermissionDenied("Only administrators may export performance PDFs.")
        try:
            if request.query_params.get("strategy","v55_long")!=v55.STRATEGY:
                raise ValueError("Strategy source not configured.")
            wallet=int(request.query_params.get("wallet",100000))
            if wallet not in v55.WALLETS:
                raise ValueError("Unsupported wallet")
            start,end=[date.fromisoformat(request.query_params[k]).isoformat() if k in request.query_params else None for k in ("from","to")]
            if start and end and start>end:
                raise ValueError("Invalid date range")
            result=v55.comparison(org.pk,request.user.pk,wallet,start,end,matched=private_report_allowed(request))
            result["can_export_pdf"]=can_export
            if export is not None:
                if export != "pdf":
                    raise ValueError("Unsupported export")
                mode=request.query_params.get("mode","backtest")
                if mode not in ("backtest","forward"):
                    raise ValueError("Unknown performance mode")
                result={"filename":f"v55-{mode}-performance.pdf",
                        "pdf_base64":b64encode(performance_pdf(result,mode)).decode("ascii")}
            elif "page" in request.query_params:
                page=int(request.query_params["page"])
                if page < 1:
                    raise ValueError("Invalid page")
                for mode in ("backtest","forward"):
                    section=result[mode]
                    days=section["days"]
                    section["first_date"]=days[0]["date"] if days else None
                    section["last_date"]=days[-1]["date"] if days else None
                    paginator=Paginator(list(reversed(days)),20)
                    current=paginator.get_page(page)
                    section["days"]=list(reversed(current.object_list))
                    section["pagination"]={"page":current.number,"pages":paginator.num_pages,
                        "count":paginator.count,"page_size":20}

        except (ValueError,KeyError,OSError) as exc:
            raise ValidationError("Performance records unavailable or invalid selection.") from exc
        response=success_response(data=result)
        response["Cache-Control"]="private, no-store"
        return response
