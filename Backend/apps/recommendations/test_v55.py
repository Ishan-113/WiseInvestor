import json
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from django.test import TestCase, override_settings
from rest_framework.test import APIRequestFactory, force_authenticate
from apps.organizations import test_researcher_workflow as fixtures
from .models import PaperCall, PaperFill
from .v55 import api, paper, portal, settlement


@override_settings(DEBUG=True, OTP_USE_DJANGO_CACHE=True, CELERY_TASK_ALWAYS_EAGER=True)
class PaperTests(TestCase):
    setUp = fixtures.ResearcherDirectoryAndWorkspaceTests.setUp
    _login_web = fixtures.ResearcherDirectoryAndWorkspaceTests._login_web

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
            portal.ZerodhaKiteClient, "exchange_request_token",
            return_value={"access_token": "test-access"},
        ) as exchange:
            desk_page = analyst.get(desk)
            self.assertContains(desk_page, "V55 Paper Trader")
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
            self.assertContains(client.get("/o/alpha-advisory/workspace/v55/?stock=test"), "No breakout by 09:40")
        self.assertIn("Scan complete", html)
        self.assertNotIn("Waiting for", html)
