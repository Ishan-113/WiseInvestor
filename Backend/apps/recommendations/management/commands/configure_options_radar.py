"""Explicit local configuration; dry run by default; never enables orders."""
from django.core.management.base import BaseCommand, CommandError
from apps.organizations.models import Organization, OrganizationMembership
from apps.recommendations.strategy_models import StrategyDefinition, StrategyAssignment
from apps.recommendations.options_radar.engine import CODE, VERSION

class Command(BaseCommand):
    def add_arguments(self,p):
        p.add_argument("--organization",required=True)
        p.add_argument("--member-id",type=int,action="append",default=[])
        p.add_argument("--symbol",action="append",default=[])
        p.add_argument("--apply",action="store_true")

    def handle(self,*args,**opts):
        org=Organization.objects.filter(slug=opts["organization"],is_active=True).first()
        if not org:
            raise CommandError("Unknown organization")
        members=list(OrganizationMembership.objects.filter(pk__in=opts["member_id"],organization=org,is_active=True))
        if len(members)!=len(set(opts["member_id"])):
            raise CommandError("All memberships must be active in the selected organization")
        symbols=sorted(set(s.upper() for s in opts["symbol"])) or ["NIFTY"]
        self.stdout.write(f"Options Radar: {org.slug}, {len(members)} assignments; disabled by default; symbols={symbols}")
        if opts["apply"]:
            strategy,_=StrategyDefinition.objects.get_or_create(organization=org,code=CODE,defaults={
                "name":"Options Radar","version":VERSION,"symbols":symbols,"enabled":False})
            for m in members:
                StrategyAssignment.objects.get_or_create(strategy=strategy,membership=m)
