"""DRF API view exposing strategy & portfolio analytics summary."""
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from apps.analytics.services import get_consolidated_portfolio_summary
from common.permissions import IsVerifiedUser
from common.utilities import success_response


class AnalyticsOverviewView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(tags=["Analytics"], summary="Portfolio & strategy analytics overview")
    def get(self, request):
        return success_response(data=get_consolidated_portfolio_summary(request.user))
