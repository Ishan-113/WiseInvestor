from datetime import date
from django.core.management.base import BaseCommand, CommandError
from apps.recommendations.performance import v55
from apps.recommendations.performance.storage import rebuild

class Command(BaseCommand):
    help="Export closed strategy trades from source or rebuild a stored summary."
    def add_arguments(self,parser):
        parser.add_argument("action",choices=("export","summarize","export-report"))
        parser.add_argument("--strategy",default="v55_long")
        parser.add_argument("--mode",choices=("backtest","forward"),default="forward")
        parser.add_argument("--date",type=date.fromisoformat)
        parser.add_argument("--organization",type=int)
        parser.add_argument("--user",type=int)
        parser.add_argument("--wallet",type=int,default=100000)
        parser.add_argument("--all",action="store_true")

    def handle(self,*args,**opts):
        if opts["strategy"]!=v55.STRATEGY:
            raise CommandError("Strategy source is not configured.")
        if opts["action"]=="export-report":
            from apps.recommendations.v55.operations import export_day
            if not opts["date"]:
                raise CommandError("Date required for operations report.")
            export_day(opts["date"])
            self.stdout.write("Operations reports saved.")
            return
        mode=opts["mode"]
        day=opts["date"]
        if mode=="backtest":
            result=v55.export_archive(day,day) if opts["action"]=="export" else rebuild(v55.archive_base(),v55.STRATEGY,mode,100000)
        elif opts["all"] and opts["action"]=="export" and day:
            self.stdout.write(str(v55.export_all(day))+" scopes exported")
            return
        else:
            org,user,wallet=opts["organization"],opts["user"],opts["wallet"]
            if not org or not user:
                raise CommandError("Private forward export requires organization and user IDs.")
            if opts["action"]=="export" and not day:
                raise CommandError("Date required for forward export.")
            result=(v55.export_forward(org,user,wallet,day) if opts["action"]=="export" else
                     rebuild(v55.forward_base(org,user,wallet),v55.STRATEGY,mode,wallet))
        self.stdout.write(f"Trades: {result['total_trades']}; net: {result['net_pnl']}; gross: {result['gross_pnl']}")
