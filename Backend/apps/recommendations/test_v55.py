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

    def test_publish_and_place(self):
        clock = paper.dt.datetime(2026,12,21,9,34,tzinfo=paper.IST)
        with TemporaryDirectory() as tmp, patch.object(paper,'now',return_value=clock), patch.object(portal,'journal',return_value=Path(tmp)), patch.object(api,'journal',return_value=Path(tmp)):
            path = '/o/alpha-advisory/workspace/v55/'
            c,_ = self._login_web(self.org_alpha.slug, self.analyst_a.email, "AnalystAPassword!123")
            (Path(tmp)/"2026-12-21.lock").touch()
            row = dict(ticker='DEMO',entry=200,target=213,stop=196,reason='pending')
            (Path(tmp)/"2026-12-21.json").write_text(json.dumps(dict(trades=[row],asof=clock.isoformat())))
            self.assertContains(c.get(path+'?symbol=DEMO'), 'New Recommendation')
            data = dict(symbol='DEMO', entry_min=200, entry_max=201, target=213, stop=196, note='Test')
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
            with patch.object(api,'quote',return_value=Decimal('202')):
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
