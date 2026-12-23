from ..v55 import scheduler
from . import v55
from .schema import IST
from datetime import datetime, time

_last_final_day = None
_last_report_slot = None


def final_export_if_due(clock=None):
    """Local scheduler only; retry failed reports and refresh late changes."""
    global _last_final_day, _last_report_slot
    clock = clock or datetime.now(IST)
    if clock.time() < time(15,30) or not scheduler.trading_day(clock.date(), automatic=True):
        return
    if _last_final_day != clock.date():
        v55.export_all(clock.date())
        _last_final_day = clock.date()
    slot = (clock.date(), clock.hour, clock.minute // 5)
    if _last_report_slot != slot:
        from ..v55.operations import export_day
        export_day(clock.date(), clock)
        _last_report_slot = slot
