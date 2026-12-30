"""Optional local worker for an analyst-armed V55 Nifty PAPER session."""
from datetime import datetime, time as wall_time
from time import sleep

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from ...v55 import paper
from ...v55.portal import _analyst_kite_membership
from ...v55.scheduler import trading_day
from ...v55_nifty.models import NiftyPaperSession
from ...v55_nifty.portal import poll


class Command(BaseCommand):
    help = "Observe a local analyst-armed V55 Nifty PAPER session until stopped or closed."

    def add_arguments(self, parser):
        parser.add_argument("organization_slug")

    def handle(self, organization_slug, **options):
        now = paper.now()
        if not settings.DEBUG or not trading_day(now.date(), automatic=True) or not 0 <= paper.offset(now) < 375:
            raise CommandError("A regular local NSE PAPER session is required.")
        sessions = NiftyPaperSession.objects.select_related("organization", "analyst")
        session = sessions.filter(organization__slug=organization_slug, day=now.date(), active=True).first()
        if session is None:
            raise CommandError("Start Paper Scan from the organization analyst desk first.")
        start = datetime.combine(now.date(), wall_time(9, 15), tzinfo=paper.IST)
        while session.active:
            if not _analyst_kite_membership(session.analyst, session.organization):
                raise CommandError("Session analyst no longer has organization research access.")
            poll(session, start, paper.now())
            sleep(13)
            session.refresh_from_db()
        self.stdout.write("V55 Nifty PAPER observation ended.")
