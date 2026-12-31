import json
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from django.test import TestCase, override_settings
from rest_framework.test import APIRequestFactory, force_authenticate
from apps.organizations import test_researcher_workflow as fixtures
from .models import PaperCall, PaperFill
from .v55 import api, paper, portal, rules, settlement


@override_settings(DEBUG=True, OTP_USE_DJANGO_CACHE=True, CELERY_TASK_ALWAYS_EAGER=True)
class PaperTests(TestCase):
    def setUp(self):
        from apps.executions.models import TradeExecution
        from apps.orders.models import BrokerOrder

        for target in (
            "requests.Session.request",
            "integrations.brokers.zerodha_client.ZerodhaKiteClient.place_order",
            "integrations.brokers.zerodha_client.ZerodhaKiteClient.place_exit_gtt",
            "integrations.brokers.dhan_client.DhanApiClient.place_order",
            "apps.executions.tasks.submit_execution_orders_task.apply_async",
        ):
            guard = self.enterContext(patch(target, side_effect=AssertionError(target)))
            self.addCleanup(guard.assert_not_called)
        fixtures.ResearcherDirectoryAndWorkspaceTests.setUp(self)
        self.addCleanup(lambda: self.assertFalse(TradeExecution.objects.exists()))
        self.addCleanup(lambda: self.assertFalse(BrokerOrder.objects.exists()))

    _login_web = fixtures.ResearcherDirectoryAndWorkspaceTests._login_web

    def test_local_server_schedules_paper_scans_only(self):
        import runpy
        from .v55 import scheduler

        with patch.object(scheduler, "_started", False), patch.object(scheduler.sys, "argv", [
            "manage.py", "runserver", "127.0.0.1:8000", "--noreload",
        ]), patch("threading.Thread") as thread, override_settings(
            KITE_LOCAL_QUOTE_SESSION_FILE="mock", V55_AUTO_SCAN_ENABLED=True,
        ):
            with override_settings(DEBUG=False):
                runpy.run_module("config.wsgi")
            thread.assert_not_called()
            runpy.run_module("config.wsgi")
            runpy.run_module("config.wsgi")  # Same serving process, no second thread.
            thread.assert_called_once_with(target=portal.scan_schedule, name="v55-paper-schedule", daemon=True)
            thread.return_value.start.assert_called_once()

    def test_automatic_scan_is_scoped_and_starts_once_without_a_request(self):
        clock = paper.dt.datetime(2026, 12, 21, 9, 15, tzinfo=paper.IST)
        with TemporaryDirectory() as tmp, patch.object(portal, "journal_root", return_value=Path(tmp)), \
                patch.object(paper, "now", return_value=clock) as now, \
                patch.object(portal, "active_local_kite_session") as session, \
                patch.object(portal, "read_local_kite_session", return_value=True), \
                patch.object(portal.threading, "Thread") as thread:
            for session.return_value in (None, ("key", "token", None)):
                portal.auto_scan()
            session.return_value = ("key", "token", self.org_alpha.pk)
            for now.return_value in (clock.replace(minute=14), clock.replace(minute=30), clock.replace(day=20)):
                portal.auto_scan()
            thread.assert_not_called()
            now.return_value = clock
            portal.auto_scan()
            portal.auto_scan()
            folder = Path(tmp) / str(self.org_alpha.pk)
            lock = folder / "2026-12-21.lock"
            thread.assert_called_once_with(target=portal.worker,
                args=(folder, lock, self.org_alpha, self.analyst_a), kwargs={"require_scoped": True}, daemon=True)
            thread.return_value.start.assert_called_once()
            self.assertTrue(lock.is_file())
            lock.unlink()
            self.assertTrue(lock.with_suffix(".started").exists())
            portal.auto_scan()
            thread.return_value.start.assert_called_once()

    def test_fresh_scanner_signal_creates_one_draft_for_existing_investor_flows(self):
        from apps.instruments.models import Exchange, Instrument
        from .models import Recommendation
        from .v55 import review

        clock = paper.dt.datetime(2026, 12, 21, 9, 32, 15, tzinfo=paper.IST)
        closed = clock.replace(second=0)
        signal = dict(
            ticker="WIRE", entry_time="09:31", entry=500.04, stop=490, target=540,
            shares=9, reason="pending",
            evidence=dict(source="kite_historical_candles", signal_at=closed.isoformat(),
                          observed_at=(closed + paper.dt.timedelta(seconds=5)).isoformat()),
        )
        state = dict(complete=False, asof=closed.isoformat(), trades=[signal])
        exchange, _ = Exchange.objects.get_or_create(
            exchange_code="NSE", defaults={"exchange_name": "NSE"},
        )
        Instrument.objects.get_or_create(
            exchange=exchange, trading_symbol="WIRE",
            defaults=dict(underlying_symbol="WIRE", instrument_type="EQ",
                          tick_size=Decimal(".05")),
        )

        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            lock = folder / f"{clock.date()}.lock"
            lock.touch()
            with patch.object(paper, "now", return_value=clock), \
                    patch.object(portal, "journal", return_value=folder), \
                    patch.object(api, "journal", return_value=folder):
                portal.publish_pending(state, lock, self.org_alpha, self.analyst_a)
                portal.publish_pending(state, lock, self.org_alpha, self.analyst_a)

                call = PaperCall.objects.get(organization=self.org_alpha, day=clock.date(), symbol="WIRE")
                draft = Recommendation.objects.get(recommendation_code=review.code_for(call))
                self.assertEqual(Recommendation.objects.filter(
                    recommendation_code=review.code_for(call),
                ).count(), 1)
                self.assertEqual(draft.status, Recommendation.Status.DRAFT)
                self.assertEqual(draft.created_by, self.analyst_a)
                self.assertEqual(draft.legs.get().recommended_quantity, 9)

                self.client.force_login(self.analyst_a)
                drafts_page = self.client.get(
                    f"/o/{self.org_alpha.slug}/workspace/?status=DRAFT",
                )
                self.assertContains(drafts_page, draft.recommendation_code)

                from rest_framework.test import APIRequestFactory, force_authenticate
                from apps.recommendations.views import RecommendationListView

                request = APIRequestFactory().get("/api/v1/recommendations/")
                force_authenticate(request, self.member_user)
                with patch("apps.recommendations.views.timezone.now", return_value=clock):
                    response = RecommendationListView.as_view()(request)
                self.assertNotIn(draft.pk, {row["id"] for row in response.data["results"]})

                draft.status = Recommendation.Status.PUBLISHED
                draft.published_at = clock
                draft.save(update_fields=["status", "published_at"])
                with patch("apps.recommendations.views.timezone.now", return_value=clock):
                    response = RecommendationListView.as_view()(request)
                self.assertIn(draft.pk, {row["id"] for row in response.data["results"]})

                (folder / f"{clock.date()}.json").write_text(json.dumps(state), encoding="utf-8")
                paper_request = APIRequestFactory().get("/api/v1/recommendations/paper/")
                force_authenticate(paper_request, self.member_user)
                response = api.PaperFeed.as_view()(paper_request)
                paper_row = next(row for row in response.data["data"] if row["id"] == call.pk)
                self.assertEqual(paper_row["live_review_id"], draft.pk)

    def test_unverified_scanner_observation_does_not_create_recommendation_draft(self):
        from .models import Recommendation

        clock = paper.dt.datetime(2026, 12, 21, 9, 32, 15, tzinfo=paper.IST)
        closed = clock.replace(second=0)
        signal = dict(
            ticker="WIRE", entry_time="09:31", entry=500, stop=490, target=540,
            shares=9, reason="pending",
            evidence=dict(source="synthetic", signal_at=closed.isoformat(),
                          observed_at=closed.isoformat()),
        )
        state = dict(complete=False, asof=closed.isoformat(), trades=[signal])
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            lock = folder / f"{clock.date()}.lock"
            lock.touch()
            with patch.object(paper, "now", return_value=clock), \
                    patch.object(portal, "journal", return_value=folder):
                portal.publish_pending(state, lock, self.org_alpha, self.analyst_a)

        self.assertFalse(Recommendation.objects.filter(
            recommendation_code__startswith="V55-SIGNAL-",
        ).exists())

    def test_signal_prepares_draft_and_only_published_draft_is_reviewable(self):
        from apps.instruments.models import Exchange, Instrument
        from .models import Recommendation
        from .v55 import review

        clock = paper.dt.datetime(2026, 12, 21, 9, 32, tzinfo=paper.IST)
        path = "/o/alpha-advisory/workspace/v55/"
        self.client.force_login(self.analyst_a)
        exchange, _ = Exchange.objects.get_or_create(exchange_code="NSE", defaults={"exchange_name": "NSE"})
        Instrument.objects.get_or_create(exchange=exchange, trading_symbol="WIRE",
            defaults=dict(underlying_symbol="WIRE", instrument_type="EQ", tick_size=Decimal(".05")))
        signal = dict(ticker="WIRE", entry_time="09:31", entry=500.04, stop=490, target=540,
            shares=9, reason="pending", evidence=dict(source="kite_historical_candles",
            signal_at=clock.isoformat(), observed_at=clock.isoformat()))
        call = PaperCall.objects.create(organization=self.org_alpha, analyst=self.analyst_a,
            day=clock.date(), symbol="WIRE", **portal.signal_prices(signal))
        with (
            TemporaryDirectory() as tmp,
            patch.object(paper, "now", return_value=clock),
            patch.object(portal, "journal", return_value=Path(tmp)),
            patch.object(api, "journal", return_value=Path(tmp)),
            patch.object(portal, "read_local_kite_session", return_value=None),
        ):
            folder = Path(tmp)
            lock = folder / "2026-12-21.lock"
            lock.touch()
            state = dict(trades=[signal], asof=clock.isoformat())
            lock.with_suffix(".json").write_text(json.dumps(state), encoding="utf-8")
            post = {"action": "prepare_recommendation", "symbol": "WIRE", "quantity": 2}
            self.assertEqual(self.client.post(path, {**post, "quantity": 99}).status_code, 302)
            self.assertFalse(Recommendation.objects.filter(recommendation_code=review.code_for(call)).exists())
            for _ in range(2):
                self.assertEqual(self.client.post(path, post).status_code, 302)
            rec = Recommendation.objects.get(recommendation_code=review.code_for(call))
            self.assertEqual(rec.status, "DRAFT")
            self.assertEqual(rec.legs.get().recommended_quantity, 2)
            self.assertEqual(rec.legs.get().entry_price_max, Decimal("500.00"))
            request = APIRequestFactory().get("/api/v1/recommendations/paper/")
            force_authenticate(request, self.member_user)
            def row():
                return next(r for r in api.PaperFeed.as_view()(request).data["data"] if r["id"] == call.pk)
            self.assertIsNone(row()["live_review_id"])
            rec.status = "PUBLISHED"
            rec.save(update_fields=["status"])
            from apps.executions.services import initiate_execution
            from common.exceptions import ValidationError
            self.assertTrue(review.review_is_current(rec, self.member_user, clock))
            self.assertEqual(row()["live_review_id"], rec.pk)
            for field, changed in (
                ("entry", signal["entry"] + 1),
                ("stop", signal["stop"] - 1),
                ("target", signal["target"] + 1),
            ):
                changed_state = json.loads(json.dumps(state))
                changed_state["trades"][0][field] = changed
                (folder / f"{clock.date()}.json").write_text(
                    json.dumps(changed_state), encoding="utf-8",
                )
                self.assertFalse(review.review_is_current(rec, self.member_user, clock))
                self.assertIsNone(row()["live_review_id"])
            changed_state = json.loads(json.dumps(state))
            changed_state["trades"][0]["evidence"]["signal_at"] = (
                clock - paper.dt.timedelta(minutes=1)
            ).isoformat()
            (folder / f"{clock.date()}.json").write_text(
                json.dumps(changed_state), encoding="utf-8",
            )
            self.assertFalse(review.review_is_current(rec, self.member_user, clock))
            self.assertIsNone(row()["live_review_id"])
            (folder / f"{clock.date()}.json").write_text(
                json.dumps(state), encoding="utf-8",
            )
            self.assertTrue(review.review_is_current(rec, self.member_user, clock))
            self.assertEqual(row()["live_review_id"], rec.pk)
            from apps.organizations.risk_controls import set_pause, strategy_key
            set_pause(key=strategy_key(self.org_alpha.pk),active=True,reason="Fixture pause",
                      actor=self.alpha_admin,organization=self.org_alpha)
            self.assertIsNone(row()["live_review_id"])
            with self.assertRaises(ValidationError) as paused:
                initiate_execution(user=self.member_user,recommendation=rec)
            self.assertEqual(paused.exception.code,"TRADING_PAUSED")
            set_pause(key=strategy_key(self.org_alpha.pk),active=False,reason="Fixture resume",
                      actor=self.alpha_admin,organization=self.org_alpha)
            self.assertEqual(row()["live_review_id"],rec.pk)
            with self.assertRaises(ValidationError) as automatic:
                initiate_execution(user=self.member_user, recommendation=rec, execution_mode="AUTOMATED")
            self.assertEqual(automatic.exception.code, "V55_REVIEW_UNAVAILABLE")
            lock.unlink()
            self.assertFalse(review.review_is_current(rec, self.member_user, clock))
            self.assertIsNone(row()["live_review_id"])
            with self.assertRaises(ValidationError) as expired:
                initiate_execution(user=self.member_user, recommendation=rec, execution_mode="ASSISTED")
            self.assertEqual(expired.exception.code, "V55_REVIEW_UNAVAILABLE")

    def test_queue_preview_is_read_only_and_blocks_stale_duplicate_and_closed_entries(self):
        clock = paper.dt.datetime(2026, 12, 21, 9, 32, tzinfo=paper.IST)
        path = "/o/alpha-advisory/workspace/v55/"
        self.client.force_login(self.analyst_a)
        trade = dict(ticker="DEMO", entry_time="09:31", entry=500, stop=490, target=540,
                     shares=9, reason="pending", qualified="Breakout above ₹499.99")
        trade["evidence"] = dict(
            source="kite_historical_candles",
            signal_at=clock.isoformat(),
            observed_at=clock.isoformat(),
            breakout_level=499.99,
            opening_gain_pct=6,
            opening_volume=600000,
            room_to_resistance_pct=7,
            pattern=27,
        )
        state = dict(trades=[trade], asof=clock.isoformat(), complete=False)
        with TemporaryDirectory() as tmp, patch.object(paper, "now", return_value=clock), \
                patch.object(portal, "journal", return_value=Path(tmp)), \
                patch.object(portal, "read_local_kite_session", return_value=None):
            lock = Path(tmp) / "2026-12-21.lock"
            lock.touch()
            def preview(data):
                lock.with_suffix(".json").write_text(json.dumps(data))
                return self.client.get(path, {"preview": "DEMO", "shares": 9000, "symbol": "DEMO"})

            page = preview(state)
            for label in ("Analyst review queue", "09:32 IST", "9 shares at ₹500.00",
                          "₹490.00", "Breakout above ₹499.99", "LIVE · REVIEW ONLY",
                          "personally submit each order", "₹20,000 virtual budget", "synthetic prices"):
                self.assertContains(page, label)
            self.assertEqual(page.context["preview"]["value"], 4500)
            self.assertContains(page, "Opening gain")
            self.assertContains(page, "Pattern 27")
            self.assertContains(page, "does not use your live balance")
            self.assertNotContains(page, "Approve &amp; publish")
            for data in ({"action":"submit_live"}, {"action":"place_order"}, {"mode":"live"}):
                self.assertEqual(self.client.post(path, data).status_code, 403)
            self.assertEqual(self.client.post(path+"?preview=DEMO", {"action":"run"}).status_code, 403)
            for bad in (dict(state, asof=(clock-paper.dt.timedelta(seconds=91)).isoformat()),
                        dict(state, asof="invalid"), dict(state, complete=True),
                        dict(state, trades=[dict(trade, entry_time="09:34")])):
                response = preview(bad)
                self.assertContains(response, "Stale data")
                self.assertIsNone(response.context["preview"])
            for fields in (dict(reason="stop"), dict(shares=0), dict(stop=600), dict(entry="NaN")):
                self.assertIsNone(preview(dict(state, trades=[dict(trade, **fields)])).context["preview"])
            with patch.object(paper, "now", return_value=clock.replace(minute=40)):
                closed = dict(state, trades=[dict(trade, entry_time="09:39")],
                              asof=clock.replace(minute=40).isoformat())
                self.assertIsNone(preview(closed).context["preview"])
            repeated = dict(state, trades=[trade, dict(trade, ticker="demo")])
            response = preview(repeated)
            self.assertContains(response, "Duplicate signal", count=1)
            self.assertEqual(len(response.context["queue"]), 1)
            self.assertEqual(response.context["queue"][0]["duplicate_count"], 1)
            self.assertIsNone(response.context["preview"])
            portal.publish_pending(repeated, lock, self.org_alpha, self.analyst_a)
            lock.unlink()
            self.assertIsNone(preview(state).context["preview"])
            self.client.force_login(self.member_user)
            self.assertEqual(self.client.get(path).status_code, 403)
            self.client.force_login(self.beta_analyst)
            self.assertEqual(self.client.get(path).status_code, 403)
        self.assertFalse(PaperCall.objects.exists())
        self.assertFalse(PaperFill.objects.exists())

    @override_settings(V55_KITE_PUBLISHER_API_KEY="fake-publisher-key")
    def test_fresh_v55_signal_opens_only_kite_hosted_order_review(self):
        clock = paper.dt.datetime(2026, 12, 21, 9, 32, tzinfo=paper.IST)
        path = "/o/alpha-advisory/workspace/v55/"
        evidence = dict(source="kite_historical_candles", signal_at=clock.isoformat(),
                        observed_at=clock.isoformat())
        trade = dict(ticker="DEMO", entry_time="09:31", entry=500, stop=490, target=540,
                     shares=9, reason="pending", evidence=evidence)
        state = dict(trades=[trade], asof=clock.isoformat(), complete=False)
        self.client.force_login(self.analyst_a)
        with TemporaryDirectory() as tmp, patch.object(paper, "now", return_value=clock), \
                patch.object(portal, "journal", return_value=Path(tmp)), \
                patch.object(portal, "read_local_kite_session", return_value=None):
            lock = Path(tmp) / "2026-12-21.lock"
            lock.touch()
            snapshot = lock.with_suffix(".json")
            snapshot.write_text(json.dumps(state))
            page = self.client.get(path, {"preview": "DEMO"})
            self.assertContains(page, "Review in Zerodha Kite")
            token = page.context["kite_review_token"]
            payload = {"action": "open_kite_review", "ticket": token, "shares": 9000}
            response = self.client.post(path, payload)
            self.assertContains(response, 'action="https://kite.zerodha.com/connect/basket"')
            self.assertContains(response, "You submit the order in Kite")
            self.assertEqual(json.loads(response.context["basket"]), [{
                "variety": "regular", "tradingsymbol": "DEMO", "exchange": "NSE",
                "transaction_type": "BUY", "order_type": "LIMIT", "product": "MIS",
                "quantity": 9, "price": 500.0, "readonly": True,
            }])
            self.assertEqual(self.client.post(path, dict(payload, ticket=token + "x")).status_code, 403)
            with self.settings(V55_KITE_PUBLISHER_API_KEY=""):
                self.assertNotContains(self.client.get(path, {"preview": "DEMO"}), "Review in Zerodha Kite")
                self.assertEqual(self.client.post(path, payload).status_code, 403)
            snapshot.write_text(json.dumps(dict(state, trades=[dict(trade, shares=10)])))
            self.assertEqual(self.client.post(path, payload).status_code, 409)
            snapshot.write_text(json.dumps(state))
            with patch.object(paper, "now", return_value=clock + paper.dt.timedelta(seconds=91)):
                self.assertEqual(self.client.post(path, payload).status_code, 409)
            self.client.force_login(self.beta_analyst)
            self.assertEqual(self.client.post(path, payload).status_code, 403)

    def test_scanner_quote_age_and_replay_budget(self):
        clock = paper.dt.datetime(2026, 12, 21, 9, 30, tzinfo=paper.IST)
        for seconds in (-1, 0, 90, 91):
            stamp = (clock - paper.dt.timedelta(seconds=seconds)).replace(tzinfo=None)
            self.assertEqual(paper.current_quote({"timestamp":str(stamp)}, clock), 0 <= seconds <= 90)
        self.assertFalse(paper.current_quote({"timestamp":"unavailable"}, clock))
        replay = rules.sample_replay()
        self.assertEqual([t["reason"] for t in replay["trades"]], ["target", "stop"])
        self.assertEqual(replay["balance"], round(20000 + sum(t["net"] for t in replay["trades"]), 2))
        self.assertLessEqual(sum(t["shares"] * t["entry"] * 1.002 for t in replay["trades"]), 20000)
        event = dict(d=1, s="DEMO", h=499.99, m=490, t=540, gain=.06, body=.8, wick=.1,
                     vol=600000, hist=[480]*9, base=True, repeat=False, ma=True,
                     bars={15:[500]*4,16:[500,541,499,540]})
        selected = []
        rules.run([event, event], selected=selected)
        result = rules.budget_replay(selected)
        self.assertEqual(len(result["trades"]), 1)
        self.assertTrue(result["trades"][0]["duplicate"])
        # ₹100 risk budget / (₹500 entry - ₹489.51 strategy stop + ₹1 costs).
        self.assertAlmostEqual(result["trades"][0]["stop"], 489.51)
        self.assertEqual(result["trades"][0]["shares"], 8)
        self.assertEqual(result["balance"], 20312)

    def test_authorized_long_scanner_auto_publishes_once_without_order_or_ra_click(self):
        from apps.instruments.models import Exchange, Instrument
        from apps.recommendations.models import Recommendation
        from apps.executions.models import TradeExecution
        from apps.orders.models import BrokerOrder
        from .v55 import review

        clock = paper.dt.datetime(2026, 12, 30, 9, 32, tzinfo=paper.IST)
        exchange, _ = Exchange.objects.get_or_create(exchange_code="NSE", defaults={"exchange_name": "NSE"})
        Instrument.objects.get_or_create(exchange=exchange, trading_symbol="AUTOFIX",
            defaults=dict(underlying_symbol="AUTOFIX",instrument_type="EQ",tick_size=Decimal(".05")))
        signal = dict(ticker="AUTOFIX", entry_time="09:31", entry=500.04, stop=490,
                      target=540, shares=9, reason="pending", evidence=dict(source="kite_historical_candles",
                      signal_at=clock.isoformat(), observed_at=clock.isoformat()))
        state = dict(trades=[signal],asof=clock.isoformat())
        with TemporaryDirectory() as tmp, patch.object(paper,"now",return_value=clock), \
             patch.object(portal,"journal",return_value=Path(tmp)), patch.object(api,"journal",return_value=Path(tmp)), \
             override_settings(V55_AUTO_REVIEW_ORGANIZATIONS=(self.org_alpha.slug,)):
            lock=Path(tmp)/f"{clock.date()}.lock";lock.touch()
            lock.with_suffix(".json").write_text(json.dumps(state),encoding="utf8")
            with self.captureOnCommitCallbacks(execute=False) as callbacks:
                portal.publish_pending(state,lock,self.org_alpha,self.analyst_a)
                portal.publish_pending(state,lock,self.org_alpha,self.analyst_a)
            call=PaperCall.objects.get(organization=self.org_alpha,day=clock.date(),symbol="AUTOFIX")
            rec=Recommendation.objects.get(organization=self.org_alpha,recommendation_code=review.code_for(call))
            self.assertEqual(rec.status,Recommendation.Status.PUBLISHED)
            self.assertEqual(callbacks,[])
            request=APIRequestFactory().get("/api/v1/recommendations/paper/")
            force_authenticate(request,self.member_user)
            rows=api.PaperFeed.as_view()(request).data["data"]
            self.assertEqual(next(r for r in rows if r["id"]==call.pk)["live_review_id"],rec.pk)
            self.assertFalse(PaperFill.objects.exists())
            self.assertFalse(TradeExecution.objects.exists())
            self.assertFalse(BrokerOrder.objects.exists())

    def test_worker_auto_publish(self):
        clock = paper.dt.datetime(2026,12,21,9,34,tzinfo=paper.IST)
        trade = dict(ticker="DEMO",entry=500,target=520,stop=490,reason="pending")
        state = dict(trades=[trade, dict(trade,ticker="DONE",reason="stop")],asof=clock.isoformat())
        def replay(folder, emit):
            emit(dict(state,asof=clock.replace(minute=30).isoformat()), {}, {})
            self.assertFalse(PaperCall.objects.exists())
            emit(state, {}, {})
            emit(state, {}, {})
        with TemporaryDirectory() as tmp, patch.object(paper,"now",return_value=clock), patch.object(paper,"main",side_effect=replay):
            lock = Path(tmp)/"2026-12-21.lock"
            lock.touch()
            portal.worker(Path(tmp), lock, self.org_alpha, self.analyst_a)
            self.assertFalse(lock.with_suffix(".error").exists())
            call = PaperCall.objects.get()
            self.assertEqual((call.symbol,call.entry_min,call.entry_max,call.stop,call.target),
                             ("DEMO",500,505,490,Decimal("530.25")))
            self.assertFalse(PaperFill.objects.exists())

    def test_worker_tracks_subscriber_after_model_target(self):
        clock = paper.dt.datetime(2026, 12, 21, 9, 10, tzinfo=paper.IST)
        symbols = ["DEMO"] + [f"T{i}" for i in range(999)]
        master = "tradingsymbol,instrument_token,segment,instrument_type\n" + "".join(
            f"{s},{k},NSE,EQ\n" for k,s in enumerate(symbols))
        universe = "SYMBOL,SERIES\n" + "".join(f"{s},EQ\n" for s in symbols)
        def read(name, **kwargs):
            if name == "instruments/NSE":
                return master
            return {"NSE:DEMO":dict(timestamp=str(clock),ohlc=dict(close=95,high=101),volume=200000)}

        def candles(read, token, start, limit, step=1):
            if step == 5:
                return {start.date():{k:[100]*5 for k in range(3)}}
            bars = {k:[100,101,99.5,100] for k in range(15,limit)}
            # V55 exits at its own target before the subscriber's higher target.
            if limit > 18:
                bars[18] = [100,107.1,100,107]
            if limit > 26:
                bars[26] = [107,115,106,110]
            return {start.date():bars}

        def wait(start, k):
            nonlocal clock
            clock = start + paper.dt.timedelta(minutes=k, seconds=4)
            if k == 17:
                call = PaperCall.objects.get()
                PaperCall.objects.filter(pk=call.pk).update(target=110)
                with patch.object(api, "journal", return_value=folder), patch.object(
                    api, "quote", return_value=Decimal("100.00")) as quote:
                    for _ in range(2):
                        req = APIRequestFactory().post("/", {"id":call.pk,"wallet":"all"}, format="json")
                        force_authenticate(req, self.analyst_b)
                        res = api.PaperFeed.as_view()(req)
                        self.assertEqual(res.status_code,200,res.data)
                    quote.assert_called_once()
                self.assertEqual(set(PaperFill.objects.values_list("placed_at", flat=True)), {clock})
                call.refresh_from_db()
                self.assertEqual(PaperFill.objects.count(),4)
                for fill in PaperFill.objects.all():
                    expected = int(Decimal(fill.wallet)*Decimal("0.005")/(Decimal("100.20")-call.stop))
                    self.assertEqual(fill.quantity,expected)

        event = dict(d=1,s="DEMO", bars={}, h=99.99, m=98, t=105, gain=.06,
                     body=.8, wick=.1, vol=600000, hist=[96]*9, base=True, repeat=False, ma=True)
        with TemporaryDirectory() as tmp, patch.object(paper,"now",side_effect=lambda:clock), patch.object(
            paper,"connect",return_value=read), patch.object(paper.requests,"get") as get, patch.object(
            paper,"candidate",return_value=event), patch.object(paper,"candles",side_effect=candles), patch.object(
            paper,"wait",side_effect=wait):
            get.return_value.content = universe.encode()
            folder = Path(tmp)/str(self.org_alpha.pk)
            folder.mkdir()
            lock = folder/f"{clock.date()}.lock"
            lock.touch()
            portal.worker(folder,lock,self.org_alpha,self.analyst_a)
            self.assertFalse(lock.with_suffix(".error").exists())
            saved = portal.snapshot(folder, clock.date())
            self.assertTrue(saved["complete"])
            self.assertIn("opening gain 6.0%", saved["trades"][0]["qualified"])
            self.assertIn("volume 600,000", PaperCall.objects.get().note)
            self.assertEqual(saved["replay"]["trades"][0]["ticker"], "DEMO")
            self.assertLess(saved["replay"]["trades"][0]["shares"], saved["trades"][0]["shares"])
            report = portal.scanner_report(saved, {"stock": "demo"})
            self.assertEqual(list(report["counts"].values()), [1000, 1, 1, 1, 1, 1])
            self.assertEqual(report["page"][0][:2], ("DEMO", "Entered"))
            gaps = portal.scanner_report(saved, {"stage": "Data gap", "page":"2"})["page"]
            self.assertEqual((gaps.paginator.count, gaps.start_index()), (999, 21))
            req = APIRequestFactory().get("/")
            force_authenticate(req,self.analyst_b)
            wallets = api.PaperFeed.as_view()(req).data["data"][0]["wallets"]
            self.assertEqual([w["wallet"] for w in wallets], [20000,100000,300000,500000])
            for w in wallets:
                result = w["settlement"]
                self.assertEqual((result["exit_time"],result["reason"]),("09:41","target"))
                net = Decimal("9.80") * result["exit_qty"]
                self.assertEqual(Decimal(result["net"]),net)
                self.assertEqual(Decimal(w["cash"]),w["wallet"]+net)
                self.assertEqual(w["cash"],w["balance"])
                self.assertEqual(w["deployed"],"0.00")
                self.assertEqual(w["day_summary"]["closed"],1)
            from .v55.wallets import balances
            accounts, today = balances(self.analyst_b,self.org_alpha.pk,clock.date()+paper.dt.timedelta(days=1))
            self.assertFalse(today)
            for w in wallets:
                self.assertEqual(accounts[w["wallet"]]["cash"],Decimal(w["cash"]))
                self.assertEqual(accounts[w["wallet"]]["closed"],0)

    def test_wallet_sizing_and_limits(self):
        from .v55.wallets import balances, size_for
        day = paper.now().date()
        accounts, _ = balances(self.analyst_a,self.org_alpha.pk,day)
        self.assertEqual([size_for(a,Decimal(500),Decimal(490)) for a in accounts.values()],
                         [9,45,136,227])
        for i in range(3):
            call = PaperCall.objects.create(organization=self.org_alpha, analyst=self.analyst_a,
                day=day, symbol=f"W{i}", entry_min=500, entry_max=505, stop=490, target=540)
            PaperFill.objects.create(user=self.analyst_a,call=call,wallet=20000,quantity=9,price=500,
                settlement={"net":"-99.00"} if i else {"partial_qty":7,"partial_price":"515.00"})
        accounts,_ = balances(self.analyst_a,self.org_alpha.pk,day)
        a=accounts[20000]
        self.assertEqual(a["cash"],20000+105-198-1000-9)
        self.assertEqual(size_for(a,Decimal(500),Decimal(490)),0)
        self.assertEqual(size_for(accounts[100000],Decimal(500),Decimal(499)),199)
        other,_=balances(self.analyst_b,self.org_alpha.pk,day)
        self.assertEqual(other[20000]["cash"],20000)
        later,_=balances(self.analyst_a,self.org_alpha.pk,day+paper.dt.timedelta(days=1))
        self.assertTrue(later[20000]["blocked"])

    def test_four_wallet_reconciliation_at_500(self):
        clock = paper.dt.datetime(2026,12,21,9,32,tzinfo=paper.IST)
        call = PaperCall.objects.create(organization=self.org_alpha, analyst=self.analyst_a,
            day=clock.date(),symbol="DEMO",entry_min=500,entry_max=505,stop=490,target=Decimal("530.25"))
        event = dict(d=1,s="DEMO",h=499.99,m=490,t=530.25,gain=.06,body=.8,wick=.1,
                     vol=600000,hist=[480]*9,base=True,repeat=False,ma=True,
                     bars={15:[500]*4,16:[500]*4,17:[500]*4,18:[500,531,499,530]})
        def submit(choice):
            req=APIRequestFactory().post("/",{"id":call.pk,"wallet":choice},format="json")
            force_authenticate(req,self.analyst_b)
            return api.PaperFeed.as_view()(req)
        with patch.object(paper,"now",return_value=clock), patch.object(api,"available",return_value=True), patch.object(
                api,"quote",return_value=Decimal("500.00")):
            self.assertEqual(submit(12345).status_code,400)
            self.assertEqual(submit(20000).data["data"]["quantity"],9)
            self.assertEqual(submit("all").status_code,200)
            self.assertFalse(settlement.reconcile(self.org_alpha,call.day,{"DEMO":event},{"DEMO":True}))
            req=APIRequestFactory().get("/")
            force_authenticate(req,self.analyst_b)
            rows=api.PaperFeed.as_view()(req).data["data"][0]["wallets"]
            for w,qty in zip(rows,[9,45,136,227],strict=True):
                result=w["settlement"]
                self.assertEqual(result["exit_qty"],qty)
                self.assertEqual(Decimal(result["costs"]),qty)
                self.assertEqual(Decimal(w["cash"]),w["wallet"]+qty*Decimal("29.25"))
                self.assertEqual(result["reason"],"target")

    def test_independent_subscriber_exits(self):
        clock = paper.dt.datetime(2026, 12, 21, 9, 32, 15, tzinfo=paper.IST)
        call = PaperCall.objects.create(organization=self.org_alpha, analyst=self.analyst_a,
            day=clock.date(), symbol="DEMO", entry_min=100, entry_max=101, stop=98, target=110)
        bars = {15: [100, 101, 99, 100], 16: [100, 100, 100, 100],
                17: [100, 120, 90, 101], 18: [101, 103.5, 100, 103]}
        event = dict(s="DEMO", bars=bars, h=99.99, m=98, t=110, gain=.08,
                     body=.8, wick=.1, vol=600000, hist=[96]*9, base=True, repeat=False, ma=True)
        def reconcile():
            return settlement.reconcile(self.org_alpha, call.day, {"DEMO": event}, {"DEMO": True})

        with TemporaryDirectory() as tmp, patch.object(paper, "now", return_value=clock), patch.object(api, "journal", return_value=Path(tmp)):
            (Path(tmp)/"2026-12-21.lock").touch()
            (Path(tmp)/"2026-12-21.json").write_text(json.dumps(dict(asof=clock.isoformat(),
                trades=[dict(ticker="DEMO", reason="pending", entry=100, stop=98, target=110)])))
            def request(user, method):
                req = getattr(APIRequestFactory(), method)("/", {"id":call.pk}, format="json")
                force_authenticate(req,user)
                res = api.PaperFeed.as_view()(req)
                self.assertEqual(res.status_code, 200, res.data)
                return res.data["data"]

            for user, price in [(self.analyst_a, "100"), (self.analyst_b, "101")]:
                with patch.object(api,"quote",return_value=Decimal(price)):
                    request(user, "post")
            self.assertEqual(reconcile(), {"DEMO"})
            a = PaperFill.objects.get(user=self.analyst_a)
            b = PaperFill.objects.get(user=self.analyst_b)
            self.assertEqual(a.settlement["partial_qty"], a.quantity*4//5)
            self.assertNotIn("partial_qty", b.settlement)
            self.assertNotIn("net", a.settlement)
            bars[19] = [102, 102, 99, 100]
            self.assertEqual(reconcile(), {"DEMO"})
            a.refresh_from_db()
            self.assertEqual(a.settlement["reason"], "breakeven")
            self.assertEqual(Decimal(a.settlement["net"]), Decimal("2.80")*(a.quantity*4//5))
            bars[20] = [97, 98, 96, 97]
            self.assertFalse(reconcile())
            self.assertFalse(reconcile())
            row = request(self.analyst_b, "get")[0]
            self.assertEqual(row["settlement"]["exit_price"], "97.00")
            self.assertEqual(row["settlement"]["reason"], "stop")
            expected = settlement.money(Decimal("-4.202") * b.quantity)
            self.assertEqual(row["day_summary"], {"net":str(expected),"open":0,"closed":1})
            self.assertEqual(request(self.analyst_a,"get")[0]["settlement"]["net"], a.settlement["net"])
            self.assertEqual(PaperFill.objects.count(), 2)
            event["gain"] = .06
            bars[18] = [101, 111, 100, 110]
            self.assertEqual(settlement.evaluate(b, event, True)["reason"], "target")
            event["bars"] = {k:[100,101,99,100] for k in range(15,361)}
            end = settlement.evaluate(b, event, True)
            self.assertEqual((end["reason"], end["exit_time"]), ("time", "15:15"))

    def test_publish_and_place(self):
        clock = paper.dt.datetime(2026,12,21,9,34,tzinfo=paper.IST)
        with TemporaryDirectory() as tmp, patch.object(paper,'now',return_value=clock), patch.object(portal,'journal',return_value=Path(tmp)), patch.object(api,'journal',return_value=Path(tmp)):
            path = '/o/alpha-advisory/workspace/v55/'
            c,_ = self._login_web(self.org_alpha.slug, self.analyst_a.email, "AnalystAPassword!123")
            (Path(tmp)/"2026-12-21.lock").touch()
            signal_at = clock.replace(second=0)
            row = dict(ticker='DEMO',entry=200,target=213,stop=196,reason='pending',shares=9,
                       entry_time='09:33',evidence=dict(source='kite_historical_candles',
                       signal_at=signal_at.isoformat(),observed_at=clock.isoformat()))
            state_path = Path(tmp)/"2026-12-21.json"
            state = dict(trades=[row],asof=clock.isoformat())
            state_path.write_text(json.dumps(state))
            self.assertContains(c.get(path+'?symbol=DEMO'), 'New Recommendation')
            data = dict(symbol='DEMO', entry_min=200, entry_max=202, target=213, stop=196, note='Test')
            self.assertEqual(portal.entry_ceiling(Decimal("1085.01")), Decimal("1095.86"))
            self.assertEqual(portal.entry_ceiling(Decimal("100.50")), Decimal("101.51"))
            c.post(path, dict(data,entry_max=203))
            c.post(path, dict(data,target=212))
            c.post(path, dict(data,stop=210))
            self.assertFalse(PaperCall.objects.exists())
            c.post(path, data)
            c.post(path, data)
            call=PaperCall.objects.get()
            self.assertTrue(api.available(call))
            expired = {**row, 'entry_time': '09:31', 'evidence': {
                **row['evidence'], 'signal_at': (clock - paper.dt.timedelta(minutes=2)).isoformat(),
            }}
            state_path.write_text(json.dumps({**state, 'trades': [expired]}))
            self.assertFalse(api.available(call))
            state_path.write_text(json.dumps(state))
            def request(user, method='post'):
                r=getattr(APIRequestFactory(),method)('/api/v1/recommendations/paper/',{'id':call.pk},format='json')
                force_authenticate(r,user)
                return api.PaperFeed.as_view()(r)
            self.assertEqual(request(self.analyst_b,'get').status_code,200)
            self.assertNotEqual(request(self.beta_analyst).status_code,200)
            with patch.object(api,'quote',return_value=Decimal('202.01')):
                self.assertNotEqual(request(self.analyst_b).status_code,200)
            self.assertFalse(PaperFill.objects.exists())
            with patch.object(api,'quote',return_value=Decimal('201')):
                for _ in range(2):
                    res=request(self.analyst_b)
                    self.assertEqual(res.status_code,200,res.data)
            self.assertEqual(PaperFill.objects.get().price,201)
            with patch.object(paper,'now',return_value=clock.replace(minute=40)):
                self.assertFalse(api.available(call))


    @override_settings(INSTRUMENT_API_KEY="demo", INSTRUMENT_API_SECRET="test-secret")
    def test_only_superadmin_can_connect_kite_for_the_selected_organization(self):
        from urllib.parse import parse_qs, urlsplit

        from django.contrib.auth import get_user_model
        from django.urls import reverse
        from apps.marketdata.local_kite_quotes import read_local_kite_session

        analyst, _ = self._login_web(self.org_alpha.slug, self.analyst_a.email, "AnalystAPassword!123")
        desk = reverse("org_portal:v55", kwargs={"organization_slug": self.org_alpha.slug})
        workspace = reverse("org_portal:researcher_workspace", kwargs={"organization_slug": self.org_alpha.slug})
        settings_url = reverse("superadmin:kite_sessions")
        relay = reverse("brokers:broker-callback-relay")
        self.client.force_login(get_user_model().objects.create_superuser(
            email="v55-platform@example.invalid", password=None,
        ))
        with TemporaryDirectory() as tmp, override_settings(
            KITE_LOCAL_QUOTE_SESSION_FILE=Path(tmp) / "session",
        ), patch.object(portal, "journal", return_value=Path(tmp)), patch.object(
            portal, "paper_monitoring_active", return_value=False
        ), patch.object(
            portal.ZerodhaKiteClient, "exchange_request_token",
            return_value={"access_token": "test-access"},
        ) as exchange:
            desk_page = analyst.get(desk)
            self.assertContains(desk_page, "V55 Strategy Scanner")
            self.assertNotContains(desk_page, "PAPER MODE")
            self.assertNotContains(desk_page, 'value="connect"')
            self.assertEqual(desk_page.context["active_nav"], "org_strategies")
            labels = [item["label"] for item in desk_page.context["org_nav_items"]]
            self.assertEqual(labels[labels.index("Recommendations") + 1], "Strategies")
            self.assertNotContains(analyst.get(workspace), ">V55 Paper Trader</a>")
            self.assertEqual(analyst.post(desk, {"action": "connect"}).status_code, 403)
            self.assertEqual(analyst.get(settings_url).status_code, 403)
            self.assertEqual(analyst.post(settings_url, {"organization": self.org_alpha.slug}).status_code, 403)
            dashboard = self.client.get(reverse("superadmin:dashboard"))
            self.assertContains(dashboard, "Manage Kite connections")
            self.assertContains(self.client.get(settings_url), "Connect Kite")
            login = self.client.post(settings_url, {"organization": self.org_alpha.slug})
            self.assertEqual(login.status_code, 302)
            query = parse_qs(urlsplit(login.url).query)
            state = parse_qs(query["redirect_params"][0])["state"][0]
            self.assertEqual(self.client.get(relay, {"state": "v55-invalid"}).status_code, 400)
            params = {"state": state, "request_token": "test-code", "status": "success"}
            self.assertEqual(analyst.get(relay, params).status_code, 403)
            self.assertEqual(self.client.get(relay, params, HTTP_X_FORWARDED_FOR="203.0.113.1").status_code, 400)
            exchange.assert_not_called()
            self.assertRedirects(self.client.get(relay, params), settings_url)
            self.assertContains(self.client.get(settings_url), "Reconnect Kite")
            self.assertContains(analyst.get(desk), "Kite connected")
            self.assertEqual(read_local_kite_session(org_id=self.org_alpha.pk), ("demo", "test-access"))
            self.assertIsNone(read_local_kite_session(org_id=self.org_beta.pk))
            self.assertEqual(self.client.get(relay, params).status_code, 400)
            exchange.assert_called_once_with(request_token="test-code")


    @override_settings(INSTRUMENT_API_KEY="demo", INSTRUMENT_API_SECRET="test-secret")
    def test_admin_distinguishes_legacy_shared_and_scoped_kite_sessions(self):
        from django.contrib.auth import get_user_model
        from django.urls import reverse
        from apps.marketdata.local_kite_quotes import read_local_kite_session, save_local_kite_session

        self.client.force_login(get_user_model().objects.create_superuser(
            email="shared-kite@example.invalid", password=None,
        ))
        page = reverse("superadmin:kite_sessions")
        with TemporaryDirectory() as tmp, override_settings(KITE_LOCAL_QUOTE_SESSION_FILE=Path(tmp) / "session"):
            from common.utilities import encrypt_secret

            cutoff = paper.dt.datetime.now(paper.IST) + paper.dt.timedelta(hours=1)
            (Path(tmp) / "session").write_text(encrypt_secret(json.dumps({
                "token": "shared-legacy", "key": "demo", "expires": cutoff.isoformat(),
            })), encoding="ascii")
            self.assertContains(self.client.get(page), "Shared local session", count=2)
            self.assertEqual(read_local_kite_session(org_id=self.org_beta.pk), ("demo", "shared-legacy"))

            save_local_kite_session("first-login", org_id=self.org_alpha.pk)
            self.assertEqual(read_local_kite_session(org_id=self.org_alpha.pk), ("demo", "first-login"))
            self.assertIsNone(read_local_kite_session(org_id=self.org_beta.pk))

            save_local_kite_session("second-login", org_id=self.org_beta.pk)
            self.assertIsNone(read_local_kite_session(org_id=self.org_alpha.pk))
            self.assertEqual(read_local_kite_session(org_id=self.org_beta.pk), ("demo", "second-login"))
            self.assertNotContains(self.client.get(page), "Shared local session")

    @override_settings(INSTRUMENT_API_KEY="demo", INSTRUMENT_API_SECRET="test-secret")
    def test_other_organization_monitoring_blocks_kite_login_and_callback(self):
        from urllib.parse import parse_qs, urlsplit
        from django.contrib.auth import get_user_model
        from django.urls import reverse

        self.client.force_login(get_user_model().objects.create_superuser(
            email="locked-kite@example.invalid", password=None,
        ))
        page = reverse("superadmin:kite_sessions")
        relay = reverse("brokers:broker-callback-relay")
        clock = paper.dt.datetime(2026, 12, 21, 9, 34, tzinfo=paper.IST)
        with TemporaryDirectory() as tmp, patch.dict(portal.os.environ, {"LOCALAPPDATA": tmp}), override_settings(
            KITE_LOCAL_QUOTE_SESSION_FILE=Path(tmp) / "session",
        ), patch.object(paper, "now", return_value=clock), patch.object(
            portal.ZerodhaKiteClient, "exchange_request_token",
            return_value={"access_token": "fake-token"},
        ) as exchange:
            form = {"organization": self.org_beta.slug}
            login = self.client.post(page, form)
            query = parse_qs(urlsplit(login.url).query)
            state = parse_qs(query["redirect_params"][0])["state"][0]

            folder = portal.journal(self.org_alpha)
            folder.mkdir(parents=True)
            (folder / "2026-12-21.lock").touch()
            self.assertRedirects(self.client.post(page, form), page, fetch_redirect_response=False)
            self.assertRedirects(self.client.get(relay, {
                "state": state, "request_token": "fake-code", "status": "success",
            }), page)
            exchange.assert_not_called()

    def test_delayed_candles_and_bad_journals_cannot_authorize_entries(self):
        start = paper.dt.datetime(2026, 12, 18, 9, 15, tzinfo=paper.IST)
        now = start + paper.dt.timedelta(minutes=19)
        stale = paper.session_timestamp(start, 16, now)
        self.assertFalse(portal.fresh({"asof": stale}, now))
        self.assertTrue(portal.fresh({"asof": paper.session_timestamp(start, 19, now)}, now))
        for stamp in ("unknown", "2026-12-18T09:33:00", 123, None):
            self.assertFalse(portal.fresh({"asof": stamp}, now))
        self.assertFalse(portal.fresh({"asof": now.isoformat(), "complete": True}, now))
        with TemporaryDirectory() as temp:
            path = Path(temp) / "2026-12-18.json"
            for invalid in ("{", "null", '{"trades":[{}]}'):
                path.write_text(invalid)
                state = portal.snapshot(Path(temp), start.date())
                self.assertTrue(state["invalid"])
                self.assertFalse(state["trades"])
                self.assertEqual(path.read_text(), invalid)

    def test_failed_start_releases_session_lock(self):
        clock = paper.dt.datetime(2026, 12, 18, 9, 0, tzinfo=paper.IST)
        client, _ = self._login_web(self.org_alpha.slug, self.analyst_a.email, "AnalystAPassword!123")
        with TemporaryDirectory() as temp, patch.object(paper, "now", return_value=clock), \
                patch.object(portal, "journal", return_value=Path(temp)), \
                patch.object(portal, "read_local_kite_session", return_value=True), \
                patch.object(portal.threading.Thread, "start", side_effect=RuntimeError) as start:
            response = client.post("/o/alpha-advisory/workspace/v55/", {"action": "run"})
            self.assertEqual(response.status_code, 302)
            start.assert_called_once()
            self.assertFalse((Path(temp) / "2026-12-18.lock").exists())

    def test_malformed_paper_request_returns_validation_error(self):
        request = APIRequestFactory().post("/api/v1/recommendations/paper/", [], format="json")
        force_authenticate(request, self.member_user)
        self.assertEqual(api.PaperFeed.as_view()(request).status_code, 400)

    def test_paper_api_rejects_live_options_before_lookup(self):
        for url, payload in (
            ("/api/v1/recommendations/paper/", {"id": 1, "mode": "live"}),
            ("/api/v1/recommendations/paper/", {"id": 1, "action": "place_order"}),
            ("/api/v1/recommendations/paper/?live=1", {"id": 1}),
        ):
            request = APIRequestFactory().post(url, payload, format="json")
            force_authenticate(request, self.member_user)
            with patch.object(api, "feed") as feed:
                self.assertEqual(api.PaperFeed.as_view()(request).status_code, 400)
                feed.assert_not_called()
        self.assertFalse(PaperFill.objects.exists())

    def test_delayed_opening_report_is_not_displayed_as_ready(self):
        from django.template.loader import render_to_string
        html = render_to_string("organization/recommendations/v55_panel.html", {
            "state": {"trades": []}, "running": True, "ready": True, "scan_late": True,
            "scan_progress": {"message": "Checking opening candles: 3/20", "at": "09:39"},
        })
        self.assertIn("Opening scan delayed", html)
        self.assertIn("No new live review is eligible", html)
        self.assertIn("Checking opening candles: 3/20", html)

    def test_empty_scanner_and_legacy_journal(self):
        from django.template.loader import render_to_string
        from .v55 import rules
        decisions = {}
        event = dict(d=1,s="TEST",bars={},h=100,m=98,t=105,gain=.06,body=.8,wick=.1,
                     vol=600000,hist=[96]*9,base=True,repeat=False,ma=True)
        for bars, expected in [({}, "Watching"), ({15:[98]*4}, "Breakout"),
                               ({15:[100,101,99,100]}, "Entered"),
                               ({i:[99]*4 for i in range(15,25)}, "Breakout")]:
            event["bars"] = bars
            self.assertEqual(rules.run([event]), rules.run([event], decisions=decisions))
            self.assertEqual(decisions["TEST"][0], expected)
        state = dict(complete=True, trades=[], asof="09:40", missing_quotes=1)
        template = "organization/recommendations/v55_panel.html"
        html = render_to_string(template, {"state":state})
        self.assertIn("did not record", html)
        self.assertNotIn("Waiting for", html)
        state["scanner"] = dict(counts={"Scanned":1}, groups=[[*decisions["TEST"], ["TEST"]]])
        report = portal.scanner_report(state, {"stock":"test"})
        html = render_to_string(template, dict(state=state,report=report))
        self.assertIn("No breakout by 09:40", html)
        client, _ = self._login_web(self.org_alpha.slug, self.analyst_a.email, "AnalystAPassword!123")
        with patch.object(portal, "snapshot", return_value=state):
            dashboard = client.get("/o/alpha-advisory/dashboard/")
            self.assertContains(dashboard, "V55 Scanner Report")
            self.assertContains(dashboard, "Scanned")
            self.assertContains(dashboard, "/workspace/v55/#scanner")
            strategies = client.get("/o/alpha-advisory/workspace/v55/?stock=test")
            self.assertContains(strategies, "No breakout by 09:40")
            self.assertContains(strategies, "Historical backtest")
            self.assertContains(strategies, "41.3%")
            self.assertContains(strategies, "Historical simulation, not live performance.")
        self.assertIn("Scan complete", html)
        self.assertNotIn("Waiting for", html)
