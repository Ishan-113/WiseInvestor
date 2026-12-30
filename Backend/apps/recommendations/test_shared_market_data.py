"""Tests and benchmark for unified single-flight MarketDataHub across V55 Long and Hybrid."""
import datetime as dt
import threading
import time
from unittest.mock import patch

from django.test import TestCase

from apps.recommendations.models import Recommendation
from apps.recommendations.shared_market_data import MarketDataHub, SharedRateLimiter
from apps.recommendations.v55 import paper


class SharedMarketDataTests(TestCase):
    def setUp(self):
        self.limiter = SharedRateLimiter()
        self.hub = MarketDataHub(self.limiter)

    def test_lock_timeout_never_invokes_provider_or_releases_other_owner(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import Mock

        with TemporaryDirectory() as tmp:
            hub = MarketDataHub(cache_dir=Path(tmp))
            fetch = Mock()
            with patch("apps.recommendations.shared_market_data._acquire_file_lock", side_effect=TimeoutError):
                with self.assertRaises(TimeoutError):
                    hub.get_or_fetch(org_id=8, session_fp="fixture", day=dt.date(2026, 12, 30),
                                     path="instruments/NSE", params={}, fetcher=fetch)
            fetch.assert_not_called()

    def test_delayed_minute_is_refetched_then_shared_across_hubs(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        start = dt.datetime(2026, 12, 29, 9, 15, tzinfo=paper.IST)
        attempts = []

        def fetch():
            attempts.append(1)
            return {"candles": [[(start + dt.timedelta(minutes=i)).isoformat(), 100, 101, 99, 100, 10]
                                for i in range(16 if len(attempts) == 1 else 17)]}

        def read(path, **params):
            return hub.get_or_fetch(org_id=1, session_fp="fixture", day=start.date(),
                                    path=path, params=params, fetcher=fetch)

        with TemporaryDirectory() as root:
            hub = MarketDataHub(cache_dir=Path(root))
            self.assertNotIn(16, paper.candles(read, 123, start, 17, 1)[start.date()])
            self.assertIn(16, paper.candles(read, 123, start, 17, 1)[start.date()])
            hub = MarketDataHub(cache_dir=Path(root))
            self.assertIn(16, paper.candles(read, 123, start, 17, 1)[start.date()])
            self.assertEqual(len(attempts), 2)

    def test_single_flight_deduplicates_concurrent_and_sequential_requests(self):
        day = dt.date(2026, 12, 29)
        t0 = dt.datetime(2026, 12, 29, 9, 30, 5, tzinfo=paper.IST)
        http_calls = {"instruments": 0, "quote": 0, "historical": 0}
        lock = threading.Lock()

        class FakeResp:
            def __init__(self, status_code, content=b"", payload=None):
                self.status_code = status_code
                self.content = content
                self._payload = payload

            def json(self):
                return {"status": "success", "data": self._payload}

        def fake_get(url, params=None, headers=None, timeout=None, allow_redirects=False):
            path = url.replace("https://api.kite.trade/", "")
            with lock:
                if path == "instruments/NSE":
                    http_calls["instruments"] += 1
                    time.sleep(0.02)
                    return FakeResp(200, content=b"tradingsymbol,instrument_token,segment,instrument_type\nAAA,101,NSE,EQ\n")
                if path == "quote":
                    http_calls["quote"] += 1
                    return FakeResp(200, payload={
                        i: {"last_price": 150.0, "volume": 200000, "timestamp": t0.isoformat(), "ohlc": {"close": 140.0, "high": 152.0}}
                        for i in params["i"]
                    })
                http_calls["historical"] += 1
                return FakeResp(200, payload={"candles": [[f"{day}T09:15:00+05:30", 145, 150, 144, 149, 50000]]})

        with patch("apps.marketdata.local_kite_quotes.active_local_kite_session", return_value=("k1", "t1", 8)), \
             patch("apps.recommendations.v55.paper.requests.get", side_effect=fake_get), \
             patch("apps.recommendations.v55.paper.now", return_value=t0):
            r_long = paper.connect(8, require_scoped=True, hub=self.hub)
            r_hybrid = paper.connect(8, require_scoped=True, hub=self.hub)

            # Concurrent instruments/NSE fetch -> coalesced to 1 HTTP call
            results = []
            threads = [
                threading.Thread(target=lambda: results.append(r_long("instruments/NSE"))),
                threading.Thread(target=lambda: results.append(r_hybrid("instruments/NSE"))),
            ]
            for th in threads:
                th.start()
            for th in threads:
                th.join()
            self.assertEqual(len(results), 2)
            self.assertEqual(http_calls["instruments"], 1)

            # Short synthetic 2,470-symbol universe fits five <=500 URL-safe batches; Hybrid gets no extra calls. Real symbols may need more URL-limited batches.
            syms = [f"SYM{i:04d}" for i in range(2470)]
            q1, g1, d1 = paper.collect_opening_quotes(r_long, syms, t0 - dt.timedelta(minutes=15), lambda *a, **k: None)
            self.assertEqual(http_calls["quote"], 5)
            q2, g2, d2 = paper.collect_opening_quotes(r_hybrid, syms, t0 - dt.timedelta(minutes=15), lambda *a, **k: None)
            self.assertEqual(len(q1), 2470)
            self.assertEqual(len(q2), 2470)
            self.assertEqual(g1, {})
            self.assertEqual(g2, {})
            self.assertEqual(http_calls["quote"], 5)

            # Historical 5m call for same token -> 1 HTTP call shared across both
            r_long("instruments/historical/101/5minute", **{"from": f"{day} 09:15:00", "to": f"{day} 09:29:59"})
            r_hybrid("instruments/historical/101/5minute", **{"from": f"{day} 09:15:00", "to": f"{day} 09:29:59"})
            self.assertEqual(http_calls["historical"], 1)
            self.assertEqual(Recommendation.objects.count(), 0)

    def test_session_and_consumer_isolation(self):
        t0 = dt.datetime(2026, 12, 29, 9, 30, 5, tzinfo=paper.IST)
        calls = {"n": 0}

        class FakeResp:
            status_code = 200
            content = b"tradingsymbol,instrument_token,segment,instrument_type\nAAA,101,NSE,EQ\n"
            def json(self):
                return {"status": "success", "data": {"NSE:AAA": {"last_price": 150.0, "volume": 200000, "timestamp": t0.isoformat(), "ohlc": {"close": 140.0, "high": 152.0}}}}

        with patch("apps.recommendations.v55.paper.requests.get", side_effect=lambda *a, **k: (calls.__setitem__("n", calls["n"] + 1) or FakeResp())), \
             patch("apps.recommendations.v55.paper.now", return_value=t0):
            with patch("apps.marketdata.local_kite_quotes.active_local_kite_session", return_value=("k1", "tokA", 8)):
                r1 = paper.connect(8, require_scoped=True, hub=self.hub)
                q1, _, _ = paper.collect_opening_quotes(r1, ["AAA"], t0 - dt.timedelta(minutes=15), lambda *a, **k: None)
                # Mutating returned dict or failing in Long cannot corrupt hub snapshot
                q1.clear()
                q1_again = self.hub.get_opening_snapshot(8, r1._shared_session_fp, t0.date())
                self.assertIn("AAA", q1_again["quotes"])

            # Rotating session token isolates cache key
            with patch("apps.marketdata.local_kite_quotes.active_local_kite_session", return_value=("k1", "tokB", 8)):
                r2 = paper.connect(8, require_scoped=True, hub=self.hub)
                paper.collect_opening_quotes(r2, ["AAA"], t0 - dt.timedelta(minutes=15), lambda *a, **k: None)
            self.assertEqual(calls["n"], 2)

    def test_cross_process_subprocess_reuses_opening_snapshot_with_zero_http_calls(self):
        import os
        import subprocess
        import sys
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as td:
            shared_dir = Path(td)
            t0_iso = "2026-12-29T09:30:05+05:30"

            # Process 1: Long worker fetches 2 symbols (AAA, BBB) and writes shared disk snapshot
            p1_code = f"""
import datetime as dt
from pathlib import Path
from unittest.mock import patch
import os, sys, django
os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings.test'
django.setup()
from apps.recommendations.shared_market_data import MarketDataHub, SharedRateLimiter
from apps.recommendations.v55 import paper

t0 = dt.datetime.fromisoformat('{t0_iso}')
hub = MarketDataHub(SharedRateLimiter(Path(r'{shared_dir}')), Path(r'{shared_dir}'))
class Resp:
    status_code = 200
    content = b"tradingsymbol,instrument_token,segment,instrument_type\\nAAA,101,NSE,EQ\\nBBB,102,NSE,EQ\\n"
    def json(self):
        return {{"status": "success", "data": {{
            "NSE:AAA": {{"last_price": 150.0, "volume": 200000, "timestamp": "{t0_iso}", "ohlc": {{"close": 140.0, "high": 152.0}}}},
            "NSE:BBB": {{"last_price": 160.0, "volume": 300000, "timestamp": "{t0_iso}", "ohlc": {{"close": 150.0, "high": 162.0}}}},
        }}}}
with patch("apps.marketdata.local_kite_quotes.active_local_kite_session", return_value=("k1", "tokX", 8)), \\
     patch("apps.recommendations.v55.paper.requests.get", return_value=Resp()), \\
     patch("apps.recommendations.v55.paper.now", return_value=t0):
    r = paper.connect(8, require_scoped=True, hub=hub)
    r("instruments/NSE")
    q, g, _ = paper.collect_opening_quotes(r, ["AAA", "BBB"], t0 - dt.timedelta(minutes=15), lambda *a, **k: None)
    assert len(q) == 2 and not g
"""
            # Process 2: Separate Python process (Hybrid pilot subset ["AAA"]) MUST NOT call requests.get!
            p2_code = f"""
import datetime as dt
from pathlib import Path
from unittest.mock import patch
import os, sys, django
os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings.test'
django.setup()
from apps.recommendations.shared_market_data import MarketDataHub, SharedRateLimiter
from apps.recommendations.v55 import paper

t0 = dt.datetime.fromisoformat('{t0_iso}')
hub = MarketDataHub(SharedRateLimiter(Path(r'{shared_dir}')), Path(r'{shared_dir}'))
def fail_http(*a, **k):
    raise AssertionError("Process 2 made a duplicate HTTP request!")
with patch("apps.marketdata.local_kite_quotes.active_local_kite_session", return_value=("k1", "tokX", 8)), \\
     patch("apps.recommendations.v55.paper.requests.get", side_effect=fail_http), \\
     patch("apps.recommendations.v55.paper.now", return_value=t0):
    r = paper.connect(8, require_scoped=True, hub=hub)
    inst = r("instruments/NSE")
    assert "AAA,101" in inst
    q, g, _ = paper.collect_opening_quotes(r, ["AAA"], t0 - dt.timedelta(minutes=15), lambda *a, **k: None)
    assert list(q) == ["AAA"] and not g
    assert hub.stats()["disk_hits"] >= 2
print("CROSS_PROCESS_OK")
"""
            r1 = subprocess.run([sys.executable, "-B", "-c", p1_code], capture_output=True, text=True, check=True)
            r2 = subprocess.run([sys.executable, "-B", "-c", p2_code], capture_output=True, text=True, check=True)
            self.assertIn("CROSS_PROCESS_OK", r2.stdout)

    def test_cross_process_rate_limiter_reservation_and_stale_lock_recovery(self):
        import hashlib, os, subprocess, sys, tempfile, time
        from pathlib import Path
        from apps.recommendations.shared_market_data import IST, SharedRateLimiter

        with tempfile.TemporaryDirectory() as tmp:
            shared_dir = Path(tmp)
            # Plant a stale lock file (>10s old) and verify acquire() cleans it up.
            safe_scope = hashlib.sha256("8:fp1:instruments".encode("utf8")).hexdigest()[:16]
            stale_lock = shared_dir / f"rate_{safe_scope}.lock"
            stale_lock.write_text("99999", encoding="utf8")
            old = time.time() - 30
            os.utime(stale_lock, (old, old))

            limiter = SharedRateLimiter(shared_dir)
            limiter.acquire("8:fp1", "instruments", now_fn=lambda: dt.datetime.now(IST))
            self.assertFalse(stale_lock.exists())

            # Launch two concurrent subprocesses reserving historical/instruments slots.
            code = f"""
import datetime as dt, time
from pathlib import Path
from apps.recommendations.shared_market_data import IST, SharedRateLimiter
lim = SharedRateLimiter(Path(r'{tmp}'))
lim.acquire('8:fp1', 'instruments', now_fn=lambda: dt.datetime.now(IST))
print(f"{{time.time():.4f}}")
"""
            p1 = subprocess.Popen([sys.executable, "-B", "-c", code], stdout=subprocess.PIPE, text=True)
            p2 = subprocess.Popen([sys.executable, "-B", "-c", code], stdout=subprocess.PIPE, text=True)
            t1 = float(p1.communicate(timeout=15)[0].strip())
            t2 = float(p2.communicate(timeout=15)[0].strip())
            self.assertGreaterEqual(abs(t2 - t1), 0.30)

    def test_malformed_envelope_rejected_and_empty_candles_accepted(self):
        from apps.recommendations.shared_market_data import IST, MarketDataHub, SharedRateLimiter

        hub = MarketDataHub(SharedRateLimiter())
        day = dt.date(2026, 12, 30)
        with self.assertRaisesRegex(ValueError, "Malformed historical response"):
            hub.get_or_fetch(
                org_id=8, session_fp="fp", day=day,
                path="instruments/historical/101/day", params={"from": "2026-12-29 00:00:00"},
                fetcher=lambda: {"unexpected": 1}, cacheable=True,
            )
        empty = hub.get_or_fetch(
            org_id=8, session_fp="fp", day=day,
            path="instruments/historical/101/5minute", params={"from": "2026-12-29 09:15:00"},
            fetcher=lambda: {"candles": []}, cacheable=True,
        )
        self.assertEqual(empty, {"candles": []})
