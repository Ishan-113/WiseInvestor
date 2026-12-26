"""Analyze one authorized snapshot file; offline preview by default."""
import json
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from django.core.exceptions import ValidationError
from django.utils import timezone
from apps.recommendations.options_radar.engine import analyze, stamp
from apps.recommendations.options_radar.service import record_scan
from apps.recommendations.strategy_models import StrategyDefinition

class Command(BaseCommand):
    def add_arguments(self,p):
        p.add_argument("snapshot")
        p.add_argument("--organization")
        p.add_argument("--source",required=True,help="Authorized source or clearly identified offline fixture")
        p.add_argument("--persist",action="store_true")

    def handle(self,*args,**opts):
        try:
            data=json.loads(Path(opts["snapshot"]).read_text(encoding="utf-8"))
            if opts["persist"]:
                if not opts["organization"]:
                    raise CommandError("Organization required for persistence")
                strategy=StrategyDefinition.objects.get(organization__slug=opts["organization"],code="options-radar")
                scan=record_scan(strategy,data,source=opts["source"],now=timezone.now())
                self.stdout.write(json.dumps({"id":scan.pk,"status":scan.status,"result":scan.result}))
            else:
                self.stdout.write(json.dumps(analyze(data,stamp(data["observed_at"]))))
        except (OSError,ValueError,KeyError,ValidationError,StrategyDefinition.DoesNotExist) as e:
            raise CommandError("Invalid snapshot or unavailable strategy") from e
