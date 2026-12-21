import json
from decimal import Decimal, InvalidOperation
from django.core.management.base import BaseCommand, CommandError
from apps.recommendations.models import RecommendationLeg
from apps.executions.kite_replay import replay


class Command(BaseCommand):
    help = "Mock only: replay one equity leg with a fill price and subsequent prices."

    def add_arguments(self, parser):
        parser.add_argument("leg_id", type=int)
        parser.add_argument("fill")
        parser.add_argument("quotes", nargs="+")

    def handle(self, leg_id, fill, quotes, **options):
        try:
            leg = RecommendationLeg.objects.select_related("recommendation", "instrument__exchange").get(pk=leg_id)
            result = replay(leg, Decimal(fill), [Decimal(q) for q in quotes])
        except (RecommendationLeg.DoesNotExist, ValueError, InvalidOperation) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps(result, default=str))
