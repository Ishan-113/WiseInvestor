"""Start the local GET-only Options Radar observer; never submit orders."""
from pathlib import Path
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from apps.recommendations.strategy_models import StrategyDefinition
from apps.recommendations.options_radar.engine import CODE
from apps.recommendations.options_radar.private_observer import run_observer

class Command(BaseCommand):
    help = "Observe NIFTY quotes privately and save sanitized research results. No orders or publication."

    def add_arguments(self, parser):
        parser.add_argument("--organization", required=True)
        parser.add_argument("--output-directory", required=True)

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Private Radar observation is local development only.")
        strategy=StrategyDefinition.objects.filter(organization__slug=options["organization"],
            organization__is_active=True,code=CODE).first()
        if not strategy:
            raise CommandError("Options Radar is not registered in this active organization.")
        try:
            run_observer(strategy.organization_id,Path(options["output_directory"]))
        except (OSError,RuntimeError) as exc:
            raise CommandError("Private observation could not start: "+(str(exc) if isinstance(exc,RuntimeError) else "local file error")) from exc