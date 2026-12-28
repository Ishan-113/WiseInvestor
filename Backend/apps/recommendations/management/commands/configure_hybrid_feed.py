"""Configure one explicitly selected local demo investor; never publishes or orders."""
from django.conf import settings
from django.core.management.base import BaseCommand,CommandError
from django.db import transaction
from apps.organizations.models import OrganizationMembership
from apps.recommendations.strategy_models import StrategyDefinition,StrategyAssignment
from apps.recommendations.hybrid_v55.engine import VERSION

class Command(BaseCommand):
    def add_arguments(self,parser):
        parser.add_argument("--organization",required=True)
        parser.add_argument("--member-id",type=int,required=True)
        parser.add_argument("--apply",action="store_true")
    @transaction.atomic
    def handle(self,*args,**o):
        if not settings.DEBUG or settings.FEATURE_FLAGS["AUTOMATED_EXECUTION_ENABLED"]:
            raise CommandError("Local demo only; execution must remain disabled.")
        member=OrganizationMembership.objects.select_related("organization","user").filter(
            pk=o["member_id"],organization__slug=o["organization"],organization__is_active=True,
            is_active=True,user__is_active=True,user__is_verified=True,
            role__role_name__in=("USER","ORG_MEMBER"),signup_plan__in=("SILVER","GOLD","PLATINUM")).first()
        if not member:raise CommandError("Select an active verified investor in this organization.")
        existing=StrategyDefinition.objects.select_for_update().filter(organization=member.organization,code="v55-hybrid").first()
        if existing and existing.version!=VERSION:
            raise CommandError("Existing Hybrid version differs; no change.")
        if o["apply"]:
            strategy=existing or StrategyDefinition.objects.create(
                organization=member.organization,code="v55-hybrid",name="V55 Hybrid",version=VERSION,enabled=True,symbols=[])
            if not strategy.enabled:
                raise CommandError("Existing strategy is disabled; preserve operator decision.")
            assignment,created=StrategyAssignment.objects.get_or_create(strategy=strategy,membership=member)
            if not assignment.enabled:
                raise CommandError("Existing assignment disabled; preserve operator decision.")
        self.stdout.write(f"Hybrid local feed: {member.organization.slug}, membership {member.pk}, applied={o['apply']}; no publication or execution.")
