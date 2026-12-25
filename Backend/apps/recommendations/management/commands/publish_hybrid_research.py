from pathlib import Path
from django.conf import settings
from django.core.management.base import BaseCommand,CommandError
from django.db import transaction
from apps.organizations.models import Organization
from apps.recommendations.strategy_models import HybridResearchRun
from apps.recommendations.hybrid_v55.reports import read_report,read_baselines,START,END
from apps.recommendations.hybrid_v55.engine import VERSION


class Command(BaseCommand):
    help="Import the exact audited hybrid research report, local only. No live signals or orders."
    def add_arguments(self,p):
        p.add_argument("report")
        p.add_argument("--organization",required=True)
        p.add_argument("--publish",action="store_true")
        p.add_argument("--baseline-report",help="Matching validated original V55 report")
    def handle(self,*args,**o):
        if not settings.DEBUG:raise CommandError("Development only.")
        try:
            org=Organization.objects.get(slug=o["organization"],is_active=True)
            baselines=manifest=None
            if o["baseline_report"]:
                baselines,manifest=read_baselines(Path(o["baseline_report"]),include_manifest=True)
            rows=read_report(Path(o["report"]),manifest=manifest)
            if baselines is not None:
                for scope,capital,_,summary,_ in rows:
                    summary["original_v55"]=baselines[scope,capital]
            if o["publish"]:
                with transaction.atomic():
                    for scope,capital,digest,summary,ledger in rows:
                        if baselines is None:
                            existing=HybridResearchRun.objects.select_for_update().filter(
                                organization=org,fingerprint=digest).only("summary").first()
                            if existing and "original_v55" in existing.summary:
                                # Identical source re-imports cannot silently erase the verified
                                # baseline or its tracked comparison provenance.
                                for key in ("original_v55","comparison_manifest_checked","baseline_manifest_sessions"):
                                    if key in existing.summary:summary[key]=existing.summary[key]
                        HybridResearchRun.objects.update_or_create(organization=org,fingerprint=digest,defaults=dict(
                            version=VERSION,scope=scope,capital=capital,start=START,end=END,summary=summary,ledger=ledger,published=True))
            for scope,capital,_,summary,_ in rows:
                self.stdout.write(f"{scope}: {capital}, net {summary['net']}, fills {summary['trades']}, days {summary['days']}, published={o['publish']}")
        except (OSError,ValueError,KeyError,TypeError,OverflowError,StopIteration,Organization.DoesNotExist) as exc:
            raise CommandError(f"Rejected research report: {str(exc)[:120]}") from exc

