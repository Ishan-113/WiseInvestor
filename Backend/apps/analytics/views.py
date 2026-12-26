"""DRF API view exposing strategy & portfolio analytics summary."""
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from apps.analytics.services import get_consolidated_portfolio_summary
from apps.organizations.context import resolve_organization_scope
from common import api_schema as schema
from common.permissions import IsVerifiedUser, is_platform_super_admin
from common.utilities import success_response


class AnalyticsOverviewView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Analytics"], summary="Portfolio & strategy analytics overview",
        responses={200: schema.PORTFOLIO_SUMMARY},
    )
    def get(self, request):
        org, include_unscoped = resolve_organization_scope(request)
        return success_response(
            data=get_consolidated_portfolio_summary(
                request.user,
                organization=org,
                include_unscoped=include_unscoped,
                standalone_only=(org is None and not is_platform_super_admin(request.user)),
            )
        )
