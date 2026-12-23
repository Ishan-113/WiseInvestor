from datetime import date
from django.conf import settings
from rest_framework.views import APIView
from rest_framework.exceptions import ValidationError, PermissionDenied
from common.permissions import IsVerifiedUser
from common.utilities import success_response
from apps.organizations.context import resolve_request_organization
from apps.organizations.models import OrganizationMembership
from . import v55


class StrategyPerformance(APIView):
    permission_classes=[IsVerifiedUser]

    def get(self,request):
        org=resolve_request_organization(request,required=True)
        if not OrganizationMembership.objects.filter(organization=org,organization__is_active=True,user=request.user,is_active=True).exists():
            raise PermissionDenied("Active organization membership required.")
        try:
            if request.query_params.get("strategy","v55_long")!=v55.STRATEGY:
                raise ValueError("Strategy source not configured.")
            wallet=int(request.query_params.get("wallet",100000))
            if wallet not in v55.WALLETS:
                raise ValueError("Unsupported wallet")
            start,end=[date.fromisoformat(request.query_params[k]).isoformat() if k in request.query_params else None for k in ("from","to")]
            if start and end and start>end:
                raise ValueError("Invalid date range")
            result=v55.comparison(org.pk,request.user.pk,wallet,start,end)
        except (ValueError,KeyError) as exc:
            raise ValidationError("Performance records unavailable or invalid selection.") from exc
        response=success_response(data=result)
        response["Cache-Control"]="private, no-store"
        return response
