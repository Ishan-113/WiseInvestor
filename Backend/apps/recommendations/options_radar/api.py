from django.utils import timezone
from django.db.models import F
from rest_framework.views import APIView
from common.permissions import IsVerifiedUser
from common.utilities import success_response
from apps.subscriptions.strategy_access import HasStrategyPlan
from apps.organizations.context import resolve_request_organization
from ..strategy_models import StrategyAssignment, StrategyScan


class AssignedStrategySignals(APIView):
    """Read-only investor feed. No recommendation execution IDs or order action."""
    permission_classes=[IsVerifiedUser, HasStrategyPlan]

    def get(self,request):
        org=resolve_request_organization(request,required=False)
        if org is None:
            return success_response(data={"strategies":[],"signals":[]})
        assignments=StrategyAssignment.objects.filter(membership__user=request.user,
            membership__is_active=True,membership__organization=org, membership__organization__is_active=True,
            strategy__organization=org,enabled=True)
        from ..strategy_models import StrategyPreference
        pref = StrategyPreference.objects.filter(membership__user=request.user, membership__organization=org, membership__is_active=True).first()
        if pref is not None:
            assignments = assignments.filter(strategy__code__in=pref.codes[:2] if pref.completed else [])
        strategies=[dict(code=a.strategy.code,name=a.strategy.name,version=a.strategy.version,enabled=a.strategy.enabled)
                    for a in assignments.select_related("strategy")]
        rows=StrategyScan.objects.filter(strategy_id__in=assignments.values("strategy_id"),
            strategy__enabled=True,status="published",published_at__isnull=False,published_by__isnull=False,expires_at__gt=timezone.now(),version=F("strategy__version")
            ).select_related("strategy").order_by("-observed_at")[:100]
        signals=[dict(id=s.pk,strategy=s.strategy.code,strategy_name=s.strategy.name,version=s.version,
                      symbol=s.symbol,source=s.source,observed_at=s.observed_at.isoformat(),expires_at=s.expires_at.isoformat(),
                      result=s.result,execution_enabled=False) for s in rows]
        response=success_response(data={"strategies":strategies,"signals":signals})
        response["Cache-Control"]="private, no-store"
        return response
