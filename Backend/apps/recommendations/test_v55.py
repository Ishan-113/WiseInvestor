import json
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from django.test import TestCase, override_settings
from rest_framework.test import APIRequestFactory, force_authenticate
from apps.organizations import test_researcher_workflow as fixtures
from .models import PaperCall, PaperFill
from .v55 import api, paper, portal


@override_settings(DEBUG=True, OTP_USE_DJANGO_CACHE=True, CELERY_TASK_ALWAYS_EAGER=True)
class PaperTests(TestCase):
    setUp = fixtures.ResearcherDirectoryAndWorkspaceTests.setUp
    _login_web = fixtures.ResearcherDirectoryAndWorkspaceTests._login_web

    def test_worker_auto_publish(self):
        clock = paper.dt.datetime(2026,12,21,9,34,tzinfo=paper.IST)
        trade = dict(ticker="DEMO",entry=500,target=520,stop=490,reason="pending")
        state = dict(trades=[trade, dict(trade,ticker="DONE",reason="stop")],asof=clock.isoformat())
        def replay(folder, emit):
            emit(dict(state,asof=clock.replace(minute=30).isoformat()))
            self.assertFalse(PaperCall.objects.exists())
            emit(state)
            emit(state)
        with TemporaryDirectory() as tmp, patch.object(paper,"now",return_value=clock), patch.object(paper,"main",side_effect=replay):
            lock = Path(tmp)/"2026-12-21.lock"
            lock.touch()
            portal.worker(Path(tmp), lock, self.org_alpha, self.analyst_a)
            self.assertFalse(lock.with_suffix(".error").exists())
            call = PaperCall.objects.get()
            self.assertEqual((call.symbol,call.entry_min,call.entry_max,call.stop,call.target),
                             ("DEMO",500,505,490,Decimal("530.25")))
            self.assertFalse(PaperFill.objects.exists())

    def test_publish_and_place(self):
        clock = paper.dt.datetime(2026,12,21,9,34,tzinfo=paper.IST)
        with TemporaryDirectory() as tmp, patch.object(paper,'now',return_value=clock), patch.object(portal,'journal',return_value=Path(tmp)), patch.object(api,'journal',return_value=Path(tmp)):
            path = '/o/alpha-advisory/workspace/v55/'
            c,_ = self._login_web(self.org_alpha.slug, self.analyst_a.email, "AnalystAPassword!123")
            (Path(tmp)/"2026-12-21.lock").touch()
            row = dict(ticker='DEMO',entry=200,target=213,stop=196,reason='pending')
            (Path(tmp)/"2026-12-21.json").write_text(json.dumps(dict(trades=[row],asof=clock.isoformat())))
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
    def test_kite_login(self):
        from urllib.parse import parse_qs, urlsplit
        from django.urls import reverse
        from apps.marketdata.local_kite_quotes import read_local_kite_session
        c, _ = self._login_web(self.org_alpha.slug, self.analyst_a.email, "AnalystAPassword!123")
        path = "/o/alpha-advisory/workspace/v55/"
        relay = reverse("brokers:broker-callback-relay")
        with TemporaryDirectory() as tmp, override_settings(KITE_LOCAL_QUOTE_SESSION_FILE=Path(tmp)/"session"), patch.object(
            portal.ZerodhaKiteClient, "exchange_request_token", return_value={"access_token": "test-access"}
        ) as exchange:
            self.assertContains(c.get(path), "Connect Kite")
            login = c.post(path, {"action":"connect"})
            query = parse_qs(urlsplit(login.url).query)
            state = parse_qs(query["redirect_params"][0])["state"][0]
            self.assertEqual(c.get(relay, {"state":"v55-invalid"}).status_code, 400)
            params = {"state":state,"request_token":"test-code","status":"success"}
            self.assertEqual(self.client.get(relay,params).status_code,400)
            exchange.assert_not_called()
            self.assertRedirects(c.get(relay,params),path)
            self.assertContains(c.get(path), "Reconnect Kite")
            self.assertEqual(read_local_kite_session(org_id=self.org_alpha.pk),("demo","test-access"))
            self.assertIsNone(read_local_kite_session(org_id=self.org_beta.pk))
            self.assertEqual(c.get(relay,params).status_code,400)
            exchange.assert_called_once_with(request_token="test-code")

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
