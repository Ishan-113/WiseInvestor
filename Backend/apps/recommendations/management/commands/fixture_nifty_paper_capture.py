import json
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.recommendations.v55_nifty import engine, market


class Command(BaseCommand):
    help = "Write a labeled synthetic V55 Nifty paper capture without Kite or database access."

    def handle(self, **options):
        if not settings.DEBUG:
            raise CommandError("Fixture capture is permitted only with development/test settings.")
        ist = ZoneInfo("Asia/Kolkata")
        fixture_day = date.today() + timedelta(days=1)
        expiry = fixture_day + timedelta(days=7)
        month_code = "123456789OND"[expiry.month - 1]
        series_code = f"{expiry.year % 100:02d}{month_code}{expiry.day:02d}"
        start = datetime.combine(fixture_day, datetime.min.time(), tzinfo=ist).replace(hour=9, minute=15)
        selected_at = start + timedelta(minutes=5)
        rows = []
        for token, strike, side in (
            (980001, 25350, "CE"), (980002, 25350, "PE"), (980003, 25400, "CE"),
            (980004, 25400, "PE"), (980005, 25450, "CE"), (980006, 25450, "PE"),
        ):
            rows.append(dict(segment="NFO-OPT", exchange="NFO", name="NIFTY", expiry=expiry.isoformat(),
                             instrument_type=side, tradingsymbol=f"NIFTY{series_code}{strike}{side}",
                             strike=strike, lot_size=65, tick_size=0.05, instrument_token=token))
        contracts = engine.select(rows, 25402.8, selected_at, "weekly", "all")
        bars = [
            [99.8, 100.9, 99.4, 100.6, 300], [100.6, 101.0, 100.1, 100.8, 350],
            [100.8, 101.1, 100.3, 100.95, 500], [100.95, 101.65, 100.6, 101.55, 600],
        ]
        state = dict(version=engine.VERSION, source="SYNTHETIC FIXTURE — no Kite data",
                     config=dict(engine.DEFAULTS), contracts=contracts, rows=[], trades=[],
                     selected_at=selected_at.isoformat(), selected_spot=25402.8,
                     bars={contract["symbol"]: bars for contract in contracts})
        market.record_completed_candles(state, state["bars"], start)

        def quotes(at, bid, ask):
            return {"NFO:" + contract["symbol"]: {
                "instrument_token": contract["token"], "timestamp": at.isoformat(),
                "last_trade_time": at.isoformat(), "depth": {
                    "buy": [{"price": bid, "quantity": 5000}, {"price": bid - .05, "quantity": 3000}],
                    "sell": [{"price": ask, "quantity": 5000}, {"price": ask + .05, "quantity": 3000}],
                },
            } for contract in contracts}

        entry_at = start + timedelta(minutes=20, seconds=10)
        engine.apply(state, quotes(entry_at, 101.50, 101.55), state["bars"], entry_at, 20,
                     boundary=start + timedelta(minutes=20))
        entry_rows = state["rows"]
        exit_at = entry_at + timedelta(minutes=1)
        engine.apply(state, quotes(exit_at, 99.90, 100.00), state["bars"], exit_at, 21)
        if (len(contracts) != 6 or len(entry_rows) != 6
                or any(not row.get("decision_at") or not row.get("bid_depth") for row in entry_rows)
                or len(state["completed_candles"]) != 6
                or any(len(candles) != 4 for candles in state["completed_candles"].values())
                or not state["trades"] or any("exit_at" not in trade for trade in state["trades"])):
            raise CommandError("Fixture self-check failed; output was removed.")
        destination = settings.BASE_DIR.parent / "work" / "evidence" / (
            f"nifty-paper-fixture-capture-{datetime.now(ist):%Y%m%dT%H%M%S%f}.json"
        )
        destination.parent.mkdir(parents=True, exist_ok=True)
        report = dict(label="SYNTHETIC FIXTURE ONLY — never live prices/fills/P&L",
                      source=state["source"], version=engine.VERSION, selected_spot=state["selected_spot"],
                      selected_at=state["selected_at"], contracts=contracts,
                      completed_candles=state["completed_candles"],
                      observations=[dict(decision_at=entry_at.isoformat(), rows=entry_rows),
                                    dict(decision_at=exit_at.isoformat(), rows=state["rows"])],
                      trades=state["trades"])
        with destination.open("x", encoding="utf-8") as file:
            json.dump(report, file, indent=2)
        self.stdout.write(self.style.SUCCESS(f"Six synthetic contracts, timestamped bars, quote depth, decisions and paper exits written to {destination}"))
        self.stdout.write("No Kite, broker, order, publication, or database calls were made.")
