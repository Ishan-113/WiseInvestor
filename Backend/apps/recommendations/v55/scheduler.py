"""Process guard and offline NSE calendar for the local V55 paper scheduler."""
import os
import sys
import threading

from django.conf import settings


# NSE CM annual calendar (CMTR71775) and added election closure (CMTR72260).
NSE_CM_CALENDARS = {2026: "CMTR71775+CMTR72260", 2027: "CMTR78111"}
_HOLIDAYS = frozenset(
    "2026-" + day for day in (
        "01-15", "01-26", "03-03", "03-26", "03-31", "04-03", "04-14", "05-01",
        "05-28", "06-26", "09-14", "10-02", "10-20", "11-10", "11-24", "12-25",
    )
) | frozenset(
    "2027-" + day for day in (
        "01-26", "03-10", "03-22", "03-26", "04-14", "04-15", "04-19", "05-17", "06-16", "10-29",
    )
)
_lock = threading.Lock()
_started = False


def trading_day(day, *, automatic=False):
    if day.weekday() >= 5:
        return False
    stamp = day.isoformat()
    if stamp in _HOLIDAYS or stamp in getattr(settings, "V55_NSE_EXTRA_HOLIDAYS", ()):
        return False
    known_year = day.year in NSE_CM_CALENDARS or str(day.year) in getattr(settings, "V55_NSE_CALENDAR_YEARS", ())
    return not automatic or known_year


def scheduler_allowed(argv, environ):
    if not (settings.DEBUG and getattr(settings, "V55_AUTO_SCAN_ENABLED", False)
            and getattr(settings, "KITE_LOCAL_QUOTE_SESSION_FILE", None) and argv[1:2] == ["runserver"]):
        return False
    from django.core.management.commands.runserver import Command

    try:
        opts = Command().create_parser(argv[0], "runserver").parse_args(argv[2:])
    except (Exception, SystemExit):
        return False
    if opts.use_reloader and environ.get("RUN_MAIN") != "true":
        return False
    binding = opts.addrport
    if not binding or binding.isdecimal():
        return True  # Django defaults to 127.0.0.1 (or ::1 with --ipv6).
    return binding.rpartition(":")[0] in {"127.0.0.1", "localhost", "[::1]"}


def start_local_scheduler():
    global _started
    if not scheduler_allowed(sys.argv, os.environ):
        return
    with _lock:
        if not _started:
            from .portal import scan_schedule

            threading.Thread(target=scan_schedule, name="v55-paper-schedule", daemon=True).start()
            _started = True
