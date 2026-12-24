"""Tests for .asv Instrument Master importer, dynamic workbench APIs, analysis/payoff engines, and tenant security."""
import json
from unittest.mock import patch

from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.instruments.asv_importer import import_nse_asv_file
from apps.instruments.models import Exchange, Instrument
from apps.organizations.models import Organization, OrganizationMembership
from apps.organizations.services import add_or_update_member
from apps.recommendations.analysis_engine import calculate_strategy_payoff


@override_settings(
    OTP_USE_DJANGO_CACHE=True,
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    CELERY_TASK_ALWAYS_EAGER=True,
)
class IntelligentWorkbenchTests(TestCase):
    def setUp(self):
        self.password = "StrongPass!123"
        self.org_alpha = Organization.objects.create(
            name="Alpha Advisory",
            code="ALPHA01",
            slug="alpha-advisory",
            contact_email="alpha@test.in",
            is_active=True,
        )
        self.org_beta = Organization.objects.create(
            name="Beta Capital",
            code="BETA01",
            slug="beta-capital",
            contact_email="beta@test.in",
            is_active=True,
        )

        self.analyst = User.objects.create_user(
            email="analyst@alpha.test",
            password=self.password,
            first_name="Arjun",
            last_name="Mehta",
            is_verified=True,
            is_active=True,
        )
        add_or_update_member(
            organization=self.org_alpha,
            user=self.analyst,
            role_name=Role.RoleName.RESEARCH_ANALYST,
            is_active=True,
        )

        self.member = User.objects.create_user(
            email="member@alpha.test",
            password=self.password,
            first_name="Org",
            last_name="Member",
            is_verified=True,
            is_active=True,
        )
        add_or_update_member(
            organization=self.org_alpha,
            user=self.member,
            role_name=Role.RoleName.ORG_MEMBER,
            is_active=True,
        )

    def test_new_recommendation_load_does_not_embed_large_instrument_catalog(self):
        import re
        from time import perf_counter

        nse = Exchange.objects.get(exchange_code="NSE")
        Instrument.objects.bulk_create([
            Instrument(exchange=nse, trading_symbol=f"PERFCATALOG{i:05d}",
                       underlying_symbol=f"PERFCATALOG{i:05d}", instrument_type="EQ")
            for i in range(10000)
        ])
        client = self._login_alpha(self.analyst)
        url = reverse("org_portal:recommendation_create", kwargs={"organization_slug": self.org_alpha.slug})
        start = perf_counter()
        response = client.get(url)
        print(f"Large-catalog create page: {len(response.content):,} bytes, {perf_counter()-start:.3f}s")
        self.assertEqual(response.status_code, 200)
        selects = re.findall(r'<select\b[^>]*name="legs-[^"]+-instrument"[^>]*>(.*?)</select>',
                             response.content.decode(), flags=re.S)
        self.assertEqual(len(selects), 2)  # First leg and JS empty-form template.
        self.assertEqual([part.count("<option") for part in selects], [1, 1])
        self.assertNotContains(response, "PERFCATALOG09999")
        self.assertLess(len(response.content), 200000)

        search = reverse("org_portal:workbench_instrument_search",
                         kwargs={"organization_slug": self.org_alpha.slug})
        bounded = client.get(search, {"category": "EQUITY", "exchange": "NSE", "q": "PERFCATALOG", "limit": 30})
        self.assertEqual(bounded.status_code, 200)
        self.assertEqual(len(bounded.json()["results"]), 30)
        exact = client.get(search, {"category": "EQUITY", "exchange": "NSE", "q": "PERFCATALOG09999"})
        self.assertEqual([row["trading_symbol"] for row in exact.json()["results"]], ["PERFCATALOG09999"])

    def test_lazy_leg_select_preserves_visible_bound_selection_and_validation(self):
        from apps.organizations.forms import RecommendationLegForm

        nse = Exchange.objects.get(exchange_code="NSE")
        visible = Instrument.objects.create(exchange=nse, trading_symbol="VISIBLEPICK", instrument_type="EQ")
        unrelated = Instrument.objects.create(exchange=nse, trading_symbol="UNRELATEDPICK", instrument_type="EQ")
        private = Instrument.objects.create(exchange=nse, trading_symbol="PRIVATEPICK",
                                            instrument_type="EQ", organization=self.org_beta)
        inactive = Instrument.objects.create(exchange=nse, trading_symbol="INACTIVEPICK",
                                             instrument_type="EQ", is_active=False)
        selected = RecommendationLegForm(organization=self.org_alpha, initial={"instrument": visible.pk})
        self.assertIn(f'value="{visible.pk}" selected', str(selected["instrument"]))
        self.assertNotIn("UNRELATEDPICK", str(selected["instrument"]))
        self.assertNotIn("PRIVATEPICK", str(selected["instrument"]))
        self.assertTrue(selected.fields["instrument"].queryset.filter(pk=unrelated.pk).exists())

        payload = {"instrument": visible.pk, "transaction_type": "BUY", "product_type": "CNC",
                   "quantity_type": "UNITS", "recommended_quantity": "1"}
        valid = RecommendationLegForm(data=payload, organization=self.org_alpha, category="EQUITY")
        self.assertTrue(valid.is_valid(), valid.errors)
        self.assertEqual(valid.cleaned_data["instrument"], visible)
        self.assertIn(f'value="{visible.pk}" selected', str(valid["instrument"]))
        for invalid_id in (private.pk, inactive.pk, 10**30, "invalid"):
            invalid = RecommendationLegForm(data={**payload, "instrument": invalid_id},
                                            organization=self.org_alpha, category="EQUITY")
            self.assertFalse(invalid.is_valid())
            self.assertIn("instrument", invalid.errors)
            self.assertNotIn("PRIVATEPICK", str(invalid["instrument"]))
            self.assertNotIn("INACTIVEPICK", str(invalid["instrument"]))

    def test_category_exchange_mismatch(self):
        from apps.organizations.forms import RecommendationAuthoringForm
        from apps.recommendations.serializers import AdminRecommendationWriteSerializer
        from rest_framework.exceptions import ValidationError
        for category, code in (("EQUITY", "NFO"), ("OPTIONS", "NSE"), ("FUTURES", "BSE")):
            exchange = Exchange.objects.get(exchange_code=code)
            form = RecommendationAuthoringForm(data={"category": category, "exchange": exchange.pk})
            self.assertIn("compatible", str(form.errors["exchange"]))
            with self.assertRaises(ValidationError):
                AdminRecommendationWriteSerializer().validate({"category": category, "exchange": exchange})

    def test_recommendation_api_rejects_incompatible_instrument_type_on_same_exchange(self):
        from apps.recommendations.serializers import AdminRecommendationWriteSerializer

        nfo = Exchange.objects.get(exchange_code="NFO")
        call = Instrument.objects.create(exchange=nfo, trading_symbol="AUDIT25000CE", instrument_type="CE")
        data = {
            "recommendation_code": "AUDIT-CATEGORY",
            "title": "Category validation",
            "underlying_symbol": "AUDIT",
            "strategy_type": "BULLISH",
            "category": "FUTURES",
            "exchange": nfo.pk,
            "legs": [{
                "leg_number": 1, "instrument": call.pk, "transaction_type": "BUY",
                "product_type": "NRML", "quantity_type": "LOTS", "recommended_quantity": 1,
            }],
        }
        invalid = AdminRecommendationWriteSerializer(data=data)
        self.assertFalse(invalid.is_valid(), invalid.validated_data)
        self.assertIn("not compatible", str(invalid.errors["legs"]))

        valid = AdminRecommendationWriteSerializer(data={**data, "category": "OPTIONS"})
        self.assertTrue(valid.is_valid(), valid.errors)

    def test_recommendation_api_checks_existing_legs_when_category_changes(self):
        from apps.recommendations.models import Recommendation, RecommendationLeg
        from apps.recommendations.serializers import AdminRecommendationWriteSerializer

        nfo = Exchange.objects.get(exchange_code="NFO")
        call = Instrument.objects.create(exchange=nfo, trading_symbol="CHANGE25000CE", instrument_type="CE")
        recommendation = Recommendation.objects.create(
            recommendation_code="AUDIT-UPDATE", title="Category change", category="OPTIONS",
            exchange=nfo, created_by=self.analyst,
        )
        RecommendationLeg.objects.create(
            recommendation=recommendation, leg_number=1, instrument=call,
            transaction_type="BUY", product_type="NRML", quantity_type="LOTS",
            recommended_quantity=1,
        )
        update = AdminRecommendationWriteSerializer(recommendation, data={"category": "FUTURES"}, partial=True)
        self.assertFalse(update.is_valid(), update.validated_data)
        self.assertIn("not compatible", str(update.errors["legs"]))

    def _login_alpha(self, user: User) -> Client:
        client = Client()
        res = client.post(
            reverse("org_portal:login", kwargs={"organization_slug": self.org_alpha.slug}),
            {"email": user.email, "password": self.password},
            follow=True,
        )
        self.assertEqual(res.status_code, 200)
        return client

    @override_settings(
        DEBUG=True, KITE_LOCAL_QUOTE_SESSION_FILE="test-only",
        ALLOWED_HOSTS=["testserver", "127.0.0.1"],
    )
    def test_master_options_show_calls_and_puts_without_quotes(self):
        nfo = Exchange.objects.get(exchange_code="NFO")
        Instrument.objects.create(
            exchange=nfo, trading_symbol="TEST25000CE", instrument_type="CE",
        )
        Instrument.objects.create(
            exchange=nfo, trading_symbol="TEST25000PE", instrument_type="PE",
        )
        Instrument.objects.create(exchange=nfo, trading_symbol="TESTFUT", instrument_type="FUT")
        Instrument.objects.create(exchange=nfo, trading_symbol="TESTINDEX", instrument_type="INDEX")
        Instrument.objects.create(
            exchange=nfo, trading_symbol="BETA25000CE", instrument_type="CE",
            organization=self.org_beta,
        )
        client = self._login_alpha(self.analyst)
        url = reverse("org_portal:instrument_list", kwargs={"organization_slug": self.org_alpha.slug})
        with patch(
            "apps.marketdata.local_kite_quotes.read_local_kite_session",
            return_value=("fixture-key", "fixture-token"),
        ) as read_session, patch("requests.Session.request") as broker_http:
            response = client.get(url, {"type": "OPTIONS"}, HTTP_HOST="127.0.0.1:8000")

        self.assertContains(response, "TEST25000CE")
        self.assertContains(response, "TEST25000PE")
        self.assertNotContains(response, "TESTFUT")
        self.assertNotContains(response, "BETA25000CE")
        # Index remains available in the master filter, but is not an option contract.
        self.assertContains(response, 'value="INDEX"')
        self.assertNotContains(response, "TESTINDEX")
        read_session.assert_not_called()
        broker_http.assert_not_called()
        self.assertNotContains(response, "<th>Last Traded Price</th>")
        self.assertNotContains(response, "Market price unavailable")

    def test_asv_importer_is_idempotent_and_preserves_exact_nse_data(self):
        bse_count_before = Instrument.objects.filter(exchange__exchange_code="BSE").count()
        stats1 = import_nse_asv_file()
        self.assertEqual(stats1["total_rows"], 224)
        self.assertEqual(stats1["underlyings_created"], 224)
        self.assertEqual(stats1["futures_created"], 683)

        # Re-run must detect already-complete records with zero duplicates or unnecessary writes
        stats2 = import_nse_asv_file()
        self.assertEqual(stats2["underlyings_created"], 0)
        self.assertEqual(stats2["futures_created"], 0)
        self.assertEqual(stats2["underlyings_updated"], 0)
        self.assertEqual(stats2["futures_updated"], 0)
        self.assertEqual(stats2["already_complete"], 907)
        self.assertEqual(stats2["duplicates_detected"], 0)

        # No fake BSE records created by the .asv importer
        self.assertEqual(
            Instrument.objects.filter(exchange__exchange_code="BSE").count(),
            bse_count_before,
        )
        # Verify real NIFTY index and RELIANCE equity + futures lot size
        nifty = Instrument.objects.get(exchange__exchange_code="NSE", trading_symbol="NIFTY")
        self.assertEqual(nifty.instrument_type, Instrument.InstrumentType.INDEX)
        self.assertEqual(nifty.company_name, "NIFTY 50")

        rel = Instrument.objects.get(exchange__exchange_code="NSE", trading_symbol="RELIANCE")
        self.assertEqual(rel.instrument_type, Instrument.InstrumentType.EQ)
        self.assertEqual(rel.company_name, "RELIANCE INDUSTRIES LTD")

        rel_fut = Instrument.objects.get(
            exchange__exchange_code="NSE", trading_symbol="RELIANCE-DEC-26-FUT"
        )
        self.assertEqual(rel_fut.instrument_type, Instrument.InstrumentType.FUT)
        self.assertEqual(rel_fut.lot_size, 500)

    def test_stock_selection_quote_uses_latest_configured_feed_not_mock(self):
        from datetime import timedelta
        from django.utils import timezone
        from apps.marketdata.models import MarketQuote

        exchange, _ = Exchange.objects.get_or_create(
            exchange_code="NSE", defaults={"exchange_name": "National Stock Exchange"}
        )
        stock = Instrument.objects.create(
            exchange=exchange, trading_symbol="QUOTE-ONE", underlying_symbol="QUOTE-ONE",
        )
        private = Instrument.objects.create(
            exchange=exchange, trading_symbol="QUOTE-PRIVATE",
            underlying_symbol="QUOTE-PRIVATE", organization=self.org_beta,
        )
        url = lambda inst: reverse("org_portal:workbench_instrument_quote", kwargs={
            "organization_slug": self.org_alpha.slug, "instrument_id": inst.pk,
        })
        quote = MarketQuote.objects.create(
            instrument=stock, last_price="123.45", provider="MOCK_FEED",
            quote_timestamp=timezone.now(),
        )
        analyst = self._login_alpha(self.analyst)
        with override_settings(WORKBENCH_QUOTE_PROVIDER="LICENSED_TEST_FEED"):
            missing = analyst.get(url(stock))
            self.assertEqual(missing.status_code, 200)
            self.assertIsNone(missing.json()["quote"])
            quote.provider = "LICENSED_TEST_FEED"
            quote.save(update_fields=["provider"])
            response = analyst.get(url(stock))
            data = response.json()
            self.assertEqual(data["instrument"]["id"], stock.pk)
            self.assertEqual(data["quote"]["last_price"], "123.4500")
            self.assertFalse(data["quote"]["stale"])
            self.assertIn("no-store", response["Cache-Control"])
            quote.quote_timestamp = timezone.now() - timedelta(hours=1)
            quote.save(update_fields=["quote_timestamp"])
            self.assertTrue(analyst.get(url(stock)).json()["quote"]["stale"])
            self.assertEqual(analyst.get(url(private)).status_code, 404)
        with override_settings(WORKBENCH_QUOTE_PROVIDER="MOCK_FEED"):
            self.assertIsNone(analyst.get(url(stock)).json()["quote"])

    @override_settings(
        DEBUG=True, WORKBENCH_QUOTE_PROVIDER="", KITE_LOCAL_QUOTE_SESSION_FILE="test-only",
        ALLOWED_HOSTS=["testserver", "127.0.0.1"],
    )
    def test_recommendation_selection_requests_exact_quote_without_saving_price(self):
        from zoneinfo import ZoneInfo

        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from django.utils import timezone

        exchange, _ = Exchange.objects.get_or_create(
            exchange_code="NSE", defaults={"exchange_name": "National Stock Exchange"}
        )
        stock = Instrument.objects.create(
            exchange=exchange, trading_symbol="ONDEMAND", underlying_symbol="ONDEMAND",
        )
        url = reverse("org_portal:workbench_instrument_quote", kwargs={
            "organization_slug": self.org_alpha.slug, "instrument_id": stock.pk,
        })
        analyst = self._login_alpha(self.analyst)
        with patch("apps.marketdata.local_kite_quotes.read_local_kite_session", return_value=None):
            offline = analyst.get(url, HTTP_HOST="127.0.0.1").json()
            self.assertTrue(offline["kite_admin_managed"])
            self.assertIsNone(offline["quote"])
        with patch("apps.marketdata.local_kite_quotes.read_local_kite_session",
                   return_value=("fixture-id", "fixture-token")) as login, patch(
            "requests.Session.request",
        ) as http:
            response = http.return_value
            response.status_code = 200
            as_of = timezone.localtime(timezone.now(), ZoneInfo("Asia/Kolkata")).strftime("%Y-%m-%d %H:%M:%S")
            response.json.return_value = {"data": {"NSE:ONDEMAND": {
                "last_price": "172.35", "last_trade_time": as_of,
            }}}
            with CaptureQueriesContext(connection) as queries:
                first = analyst.get(url, HTTP_HOST="127.0.0.1:8000")
                second = analyst.get(url, HTTP_HOST="127.0.0.1:8000")
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.json()["quote"], first.json()["quote"])
        self.assertEqual(first.json()["quote"]["last_price"], "172.35")
        self.assertFalse(first.json()["quote"]["stale"])
        self.assertNotIn("last_price", first.json()["instrument"])
        login.assert_called_with(org_id=self.org_alpha.pk)
        http.assert_called_once()
        self.assertEqual(http.call_args.kwargs["params"], {"i": ["NSE:ONDEMAND"]})
        self.assertFalse(any(
            query["sql"].upper().lstrip().startswith(("UPDATE ", "INSERT "))
            and any(table in query["sql"].lower() for table in ("instruments", "market_quotes"))
            for query in queries.captured_queries
        ))

    def test_workbench_apis_analysis_suggestions_ai_and_permissions(self):
        import_nse_asv_file()
        client = self._login_alpha(self.analyst)

        dashboard_res = client.get(
            reverse("org_portal:dashboard", kwargs={"organization_slug": self.org_alpha.slug})
        )
        self.assertEqual(dashboard_res.status_code, 200)
        self.assertContains(dashboard_res, "Researcher Workspace")
        self.assertContains(dashboard_res, "+ New Recommendation")

        # 1. Create page has searchable Underlying Symbol dropdown + Market Price/Estimated Total bar,
        # and does NOT have the removed upper Instrument Analysis section
        create_res = client.get(
            reverse("org_portal:recommendation_create", kwargs={"organization_slug": self.org_alpha.slug})
        )
        self.assertEqual(create_res.status_code, 200)
        self.assertNotContains(create_res, "wi-workbench-terminal")
        self.assertNotContains(create_res, "Multi-Leg Strategy Templates")
        self.assertNotContains(create_res, "AI Research Assistant")
        self.assertNotContains(create_res, "wi-underlying-autocomplete")
        self.assertNotContains(create_res, "wi-underlying-suggestions")
        self.assertContains(create_res, "wi-inst-picker")
        self.assertContains(create_res, "wi-leg-instrument-meta")
        self.assertNotContains(create_res, "wi-quote-summary-bar")
        self.assertContains(create_res, "data-leg-quote-bar")
        self.assertContains(create_res, "data-quote-url-tpl")
        self.assertContains(create_res, "Estimated Strategy Total Value")
        self.assertContains(create_res, "css/recommendation_form.css")
        self.assertContains(create_res, "data-theme-toggle")
        self.assertContains(create_res, "wi-icon-sun")
        self.assertContains(create_res, "wi-icon-moon")

        # 1b. Master page & sidebar show Master with imported .asv stock records
        master_res = client.get(
            reverse("org_portal:instrument_list", kwargs={"organization_slug": self.org_alpha.slug})
            + "?q=RELIANCE"
        )
        self.assertEqual(master_res.status_code, 200)
        self.assertContains(master_res, "Instrument Master")
        self.assertContains(master_res, "RELIANCE INDUSTRIES LTD")
        self.assertContains(master_res, ">Master<")

        # 2. Meta API returns NSE for EQUITY / INDEX / FUTURES, and empty for OPTIONS (no fake options)
        meta_eq = client.get(
            reverse("org_portal:workbench_instrument_meta", kwargs={"organization_slug": self.org_alpha.slug})
            + "?category=EQUITY"
        )
        self.assertEqual(meta_eq.status_code, 200)
        self.assertEqual([e["code"] for e in meta_eq.json()["exchanges"]], ["NSE"])

        meta_opt = client.get(
            reverse("org_portal:workbench_instrument_meta", kwargs={"organization_slug": self.org_alpha.slug})
            + "?category=OPTIONS"
        )
        self.assertEqual(meta_opt.status_code, 200)
        self.assertEqual(meta_opt.json()["exchanges"], [])

        # 3. Search by company name & symbol
        search_res = client.get(
            reverse("org_portal:workbench_instrument_search", kwargs={"organization_slug": self.org_alpha.slug})
            + "?category=EQUITY&exchange=NSE&q=RELIANCE"
        )
        self.assertEqual(search_res.status_code, 200)
        results = search_res.json()["results"]
        self.assertTrue(any(r["trading_symbol"] == "RELIANCE" for r in results))

        rel_id = next(r["id"] for r in results if r["trading_symbol"] == "RELIANCE")

        # 4. Analyze endpoint returns market_data, technical analysis, and suggestions without fabricating OI
        analyze_res = client.get(
            reverse(
                "org_portal:workbench_instrument_analyze",
                kwargs={"organization_slug": self.org_alpha.slug, "instrument_id": rel_id},
            )
        )
        self.assertEqual(analyze_res.status_code, 200)
        payload = analyze_res.json()
        self.assertTrue(payload["market_data"]["available"])
        self.assertIsNotNone(payload["analysis"]["rsi_14"])
        self.assertIsNotNone(payload["analysis"]["vwap"])
        self.assertFalse(payload["analysis"]["futures_oi_analysis"]["available"])
        self.assertTrue(payload["suggestions"]["available"])
        self.assertIn(payload["suggestions"]["action"], ("BUY", "SELL", "HOLD"))

        # 5. AI Assist strictly separates Actual Market Data, Calculated Technicals, and AI Interpretation
        ai_res = client.post(
            reverse("org_portal:workbench_ai_assist", kwargs={"organization_slug": self.org_alpha.slug}),
            data=json.dumps({"instrument_id": rel_id, "question": "What are the key levels?"}),
            content_type="application/json",
        )
        self.assertEqual(ai_res.status_code, 200)
        ai_data = ai_res.json()
        self.assertIn("actual_market_data", ai_data)
        self.assertIn("calculated_technicals", ai_data)
        self.assertIn("ai_interpretation", ai_data)
        self.assertIn("RELIANCE", ai_data["ai_interpretation"]["answer"])

        # 6. Multi-tenant & role permission checks
        # Analyst from alpha cannot access beta's workbench API
        cross_res = client.get(
            reverse("org_portal:workbench_instrument_meta", kwargs={"organization_slug": self.org_beta.slug})
        )
        self.assertEqual(cross_res.status_code, 403)

        # Org Member cannot access workbench APIs
        member_client = self._login_alpha(self.member)
        member_res = member_client.get(
            reverse("org_portal:workbench_instrument_meta", kwargs={"organization_slug": self.org_alpha.slug})
        )
        self.assertEqual(member_res.status_code, 403)

    def test_authoring_page_theme_preference_persists_for_analysts_in_multiple_orgs(self):
        beta_analyst = User.objects.create_user(
            email="analyst@beta.test",
            password=self.password,
            first_name="Beena",
            last_name="Shah",
            is_verified=True,
            is_active=True,
        )
        add_or_update_member(
            organization=self.org_beta,
            user=beta_analyst,
            role_name=Role.RoleName.RESEARCH_ANALYST,
            is_active=True,
        )

        for organization, user in (
            (self.org_alpha, self.analyst),
            (self.org_beta, beta_analyst),
        ):
            with self.subTest(organization=organization.slug):
                client = Client()
                login_res = client.post(
                    reverse("org_portal:login", kwargs={"organization_slug": organization.slug}),
                    {"email": user.email, "password": self.password},
                    follow=True,
                )
                self.assertEqual(login_res.status_code, 200)

                create_url = reverse(
                    "org_portal:recommendation_create",
                    kwargs={"organization_slug": organization.slug},
                )
                create_res = client.get(create_url)
                self.assertEqual(create_res.status_code, 200)
                self.assertContains(create_res, 'data-theme="dark"')

                theme_res = client.post(
                    reverse("user-theme-preference"),
                    data=json.dumps({"theme": "light"}),
                    content_type="application/json",
                )
                self.assertEqual(theme_res.status_code, 200)

                dashboard_res = client.get(
                    reverse("org_portal:dashboard", kwargs={"organization_slug": organization.slug})
                )
                self.assertContains(dashboard_res, 'data-theme="light"')

                refreshed_form = client.get(create_url)
                self.assertContains(refreshed_form, 'data-theme="light"')
                self.assertContains(refreshed_form, "css/recommendation_form.css")

    def test_deterministic_multi_leg_payoff_calculation(self):
        # Bull Call Spread: Buy 24000 CE @ 200, Sell 24200 CE @ 100, lot_size=65
        payoff = calculate_strategy_payoff(
            [
                {"side": "BUY", "instrument_type": "CE", "strike": 24000, "premium": 200, "lots": 1, "lot_size": 65},
                {"side": "SELL", "instrument_type": "CE", "strike": 24200, "premium": 100, "lots": 1, "lot_size": 65},
            ],
            spot_price=24100,
        )
        self.assertTrue(payoff["available"])
        self.assertEqual(payoff["net_premium"], -6500.0)
        self.assertEqual(payoff["max_loss"], -6500.0)
        self.assertEqual(payoff["max_profit"], 6500.0)
        self.assertIn(24100.0, payoff["breakevens"])

    def test_new_role_assignments_keep_their_role_ui_and_permissions(self):
        admin = User.objects.create_user(
            email="admin@alpha.test",
            password=self.password,
            first_name="Org",
            last_name="Admin",
            is_verified=True,
            is_active=True,
        )
        add_or_update_member(
            organization=self.org_alpha,
            user=admin,
            role_name=Role.RoleName.ORG_ADMIN,
            is_active=True,
        )
        admin_client = self._login_alpha(admin)
        member_create_url = reverse(
            "org_portal:member_create",
            kwargs={"organization_slug": self.org_alpha.slug},
        )

        assigned_users = (
            ("new-admin@alpha.test", "Organization Admin", Role.RoleName.ORG_ADMIN),
            ("new-analyst@alpha.test", "Research Analyst", Role.RoleName.RESEARCH_ANALYST),
        )
        for email, first_name, role_name in assigned_users:
            response = admin_client.post(
                member_create_url,
                {
                    "email": email,
                    "first_name": first_name,
                    "last_name": "Created",
                    "role_name": role_name,
                    "is_active": "on",
                    "password": self.password,
                    "_permissions_submitted": "1",
                },
            )
            self.assertEqual(response.status_code, 302)

            user = User.objects.get(email=email)
            membership = OrganizationMembership.objects.get(
                organization=self.org_alpha,
                user=user,
            )
            self.assertEqual(membership.role.role_name, role_name)
            self.assertTrue(user.groups.filter(name=role_name).exists())

            user_client = self._login_alpha(user)
            dashboard = user_client.get(
                reverse("org_portal:dashboard", kwargs={"organization_slug": self.org_alpha.slug})
            )
            self.assertEqual(dashboard.status_code, 200)
            self.assertEqual(
                user_client.get(
                    reverse("org_portal:dashboard", kwargs={"organization_slug": self.org_beta.slug})
                ).status_code,
                403,
            )

            if role_name == Role.RoleName.RESEARCH_ANALYST:
                self.assertTrue(user.has_perm("recommendations.add_recommendation"))
                self.assertContains(dashboard, "Researcher Workspace")
                self.assertContains(dashboard, "+ New Recommendation")
                self.assertContains(dashboard, ">Master<")
                self.assertEqual(
                    user_client.get(
                        reverse(
                            "org_portal:recommendation_create",
                            kwargs={"organization_slug": self.org_alpha.slug},
                        )
                    ).status_code,
                    200,
                )
            else:
                self.assertFalse(user.has_perm("recommendations.add_recommendation"))
                self.assertContains(dashboard, "Organisation Management")
                self.assertNotContains(dashboard, "Researcher Workspace")
                self.assertNotContains(dashboard, "+ New Recommendation")
                self.assertEqual(
                    user_client.get(
                        reverse(
                            "org_portal:recommendation_create",
                            kwargs={"organization_slug": self.org_alpha.slug},
                        )
                    ).status_code,
                    403,
                )

    def test_equity_index_futures_options_forms_and_delete_cancelled(self):
        import_nse_asv_file()
        client = self._login_alpha(self.analyst)
        nse = Exchange.objects.get(exchange_code="NSE")
        rel = Instrument.objects.get(exchange=nse, trading_symbol="RELIANCE")
        nifty = Instrument.objects.get(exchange=nse, trading_symbol="NIFTY")
        nfo = Exchange.objects.get(exchange_code="NFO")
        rel_fut = Instrument.objects.get(exchange=nse, trading_symbol="RELIANCE-DEC-26-FUT")
        rel_fut.exchange = nfo
        rel_fut.save()

        create_url = reverse(
            "org_portal:recommendation_create",
            kwargs={"organization_slug": self.org_alpha.slug},
        )

        # 1. Equity: no validity, no expiry_date, no strategy_type — uses equity_direction BUY/SELL/HOLD
        res_eq = client.post(
            create_url,
            {
                "title": "Reliance Equity Sell",
                "description": "Short-term pullback.",
                "equity_direction": "SELL",
                "category": "EQUITY",
                "underlying_symbol": "RELIANCE",
                "exchange": nse.id,
                "risk_level": "MEDIUM",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "action": "save_draft",
                "legs-TOTAL_FORMS": "1",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "20",
                "legs-0-leg_number": "1",
                "legs-0-instrument": rel.id,
                "legs-0-transaction_type": "SELL",
                "legs-0-product_type": "CNC",
                "legs-0-quantity_type": "UNITS",
                "legs-0-recommended_quantity": "10",
                "legs-0-entry_price_min": "2500",
                "legs-0-entry_price_max": "2520",
            },
            follow=False,
        )
        self.assertEqual(res_eq.status_code, 302)
        from apps.recommendations.models import Recommendation
        rec_eq = Recommendation.objects.get(title="Reliance Equity Sell")
        self.assertEqual(rec_eq.category, Recommendation.Category.EQUITY)
        self.assertEqual(rec_eq.strategy_type, Recommendation.StrategyType.BEARISH)
        self.assertIsNone(rec_eq.expiry_date)

        # 2. Index option is excluded from Category choices
        create_html = client.get(create_url).content.decode("utf-8")
        self.assertNotIn('value="INDEX"', create_html)

        # 3. Futures: enforces validity if omitted, succeeds when provided with expiry_date
        fut_missing = client.post(
            create_url,
            {
                "title": "Reliance Fut Missing Validity",
                "strategy_type": "BULLISH",
                "category": "FUTURES",
                "underlying_symbol": "RELIANCE",
                "exchange": nfo.id,
                "risk_level": "MEDIUM",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "action": "save_draft",
                "legs-TOTAL_FORMS": "1",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "20",
                "legs-0-leg_number": "1",
                "legs-0-instrument": rel_fut.id,
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "NRML",
                "legs-0-quantity_type": "LOTS",
                "legs-0-recommended_quantity": "1",
                "legs-0-entry_price_min": "2500",
            },
        )
        self.assertEqual(fut_missing.status_code, 200)
        self.assertContains(fut_missing, "Validity is required for this category.")

        res_fut = client.post(
            create_url,
            {
                "title": "Reliance Fut Long",
                "strategy_type": "BULLISH",
                "category": "FUTURES",
                "underlying_symbol": "RELIANCE",
                "exchange": nfo.id,
                "validity": "POSITIONAL",
                "expiry_date": "2026-12-31",
                "risk_level": "MEDIUM",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "action": "save_draft",
                "legs-TOTAL_FORMS": "1",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "20",
                "legs-0-leg_number": "1",
                "legs-0-instrument": rel_fut.id,
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "NRML",
                "legs-0-quantity_type": "LOTS",
                "legs-0-recommended_quantity": "1",
                "legs-0-entry_price_min": "2500",
            },
            follow=False,
        )
        self.assertEqual(
            res_fut.status_code,
            302,
            f"form_errors={res_fut.context['form'].errors if res_fut.context else None}, "
            f"leg_errors={res_fut.context['leg_formset'].errors if res_fut.context else None}",
        )

        # 4. Options: submits with OPTIONS category, validity, expiry_date
        opt_ce = Instrument.objects.create(
            exchange=nfo,
            trading_symbol="NIFTY26DEC24500CE",
            underlying_symbol="NIFTY",
            company_name="NIFTY 50",
            instrument_type=Instrument.InstrumentType.CE,
            option_type=Instrument.OptionType.CE,
            strike_price="24500.0000",
            lot_size=65,
            is_active=True,
        )
        res_opt = client.post(
            create_url,
            {
                "title": "NIFTY CE Call",
                "strategy_type": "BULLISH",
                "category": "OPTIONS",
                "underlying_symbol": "NIFTY",
                "exchange": nfo.id,
                "validity": "INTRADAY",
                "expiry_date": "2026-12-31",
                "risk_level": "HIGH",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "action": "save_draft",
                "legs-TOTAL_FORMS": "1",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "20",
                "legs-0-leg_number": "1",
                "legs-0-instrument": opt_ce.id,
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "MIS",
                "legs-0-quantity_type": "LOTS",
                "legs-0-recommended_quantity": "1",
                "legs-0-entry_price_min": "150",
            },
            follow=False,
        )
        self.assertEqual(res_opt.status_code, 302)

        # 5. Delete Recommendation: blocked on PUBLISHED, allowed on CANCELLED, visible in list
        rec_eq.status = Recommendation.Status.PUBLISHED
        rec_eq.save(update_fields=["status"])
        del_url = reverse(
            "org_portal:recommendation_delete",
            kwargs={"organization_slug": self.org_alpha.slug, "rec_id": rec_eq.id},
        )
        blocked_del = client.post(del_url, follow=False)
        self.assertEqual(blocked_del.status_code, 302)
        self.assertTrue(Recommendation.objects.filter(id=rec_eq.id).exists())

        # Cancel it and verify Delete button appears in Recommendations list & deletion succeeds
        rec_eq.status = Recommendation.Status.CANCELLED
        rec_eq.save(update_fields=["status"])
        list_res = client.get(
            reverse("org_portal:recommendation_list", kwargs={"organization_slug": self.org_alpha.slug})
        )
        self.assertContains(list_res, del_url)

        # Unauthorized member gets 403
        member_client = self._login_alpha(self.member)
        self.assertEqual(member_client.post(del_url).status_code, 403)

        # Analyst deletes cancelled recommendation
        ok_del = client.post(del_url, follow=False)
        self.assertEqual(ok_del.status_code, 302)
        self.assertFalse(Recommendation.objects.filter(id=rec_eq.id).exists())

    def test_category_aware_instrument_search_derivation_and_compatibility_validation(self):
        from apps.recommendations.models import Recommendation

        client = self._login_alpha(self.analyst)
        nse, _ = Exchange.objects.get_or_create(
            exchange_code="NSE", defaults={"exchange_name": "National Stock Exchange"}
        )
        eq_rel, _ = Instrument.objects.get_or_create(
            exchange=nse,
            trading_symbol="RELIANCE",
            defaults={
                "underlying_symbol": "RELIANCE",
                "company_name": "RELIANCE INDUSTRIES LTD",
                "instrument_type": Instrument.InstrumentType.EQ,
                "lot_size": 1,
                "is_active": True,
            },
        )
        nfo = Exchange.objects.get(exchange_code="NFO")
        fut_rel, _ = Instrument.objects.get_or_create(
            exchange=nfo,
            trading_symbol="RELIANCE-DEC-26-FUT",
            defaults={
                "underlying_symbol": "RELIANCE",
                "company_name": "RELIANCE INDUSTRIES LTD",
                "instrument_type": Instrument.InstrumentType.FUT,
                "expiry_date": "2026-12-31",
                "lot_size": 500,
                "is_active": True,
            },
        )
        opt_ce = Instrument.objects.create(
            exchange=nfo,
            trading_symbol="NIFTY26DEC24500CE",
            underlying_symbol="NIFTY",
            company_name="NIFTY 50",
            instrument_type=Instrument.InstrumentType.CE,
            option_type=Instrument.OptionType.CE,
            strike_price="24500.0000",
            expiry_date="2026-12-31",
            lot_size=65,
            is_active=True,
        )

        search_url = reverse(
            "org_portal:workbench_instrument_search",
            kwargs={"organization_slug": self.org_alpha.slug},
        )

        # 1. Category-specific search isolation
        eq_search = client.get(f"{search_url}?category=EQUITY&exchange=NSE&q=RELIANCE").json()
        self.assertTrue(any(r["id"] == eq_rel.id for r in eq_search["results"]))
        self.assertTrue(all(r["instrument_type"] == "EQ" for r in eq_search["results"]))

        fut_search = client.get(f"{search_url}?category=FUTURES&exchange=NFO&q=RELIANCE").json()
        self.assertTrue(any(r["id"] == fut_rel.id for r in fut_search["results"]))
        self.assertTrue(all(r["instrument_type"] == "FUT" for r in fut_search["results"]))

        opt_search = client.get(f"{search_url}?category=OPTIONS&exchange=NFO&q=NIFTY").json()
        self.assertTrue(any(r["id"] == opt_ce.id for r in opt_search["results"]))
        self.assertTrue(all(r["instrument_type"] in ("CE", "PE") for r in opt_search["results"]))

        # 2. Equity creation WITHOUT underlying_symbol derives it from Leg 1 instrument
        create_url = reverse(
            "org_portal:recommendation_create",
            kwargs={"organization_slug": self.org_alpha.slug},
        )
        eq_res = client.post(
            create_url,
            {
                "title": "Reliance Equity Without Underlying",
                "category": "EQUITY",
                "equity_direction": "BUY",
                "exchange": nse.id,
                "risk_level": "MEDIUM",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "action": "save_draft",
                "legs-TOTAL_FORMS": "1",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "20",
                "legs-0-leg_number": "1",
                "legs-0-instrument": eq_rel.id,
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "CNC",
                "legs-0-quantity_type": "UNITS",
                "legs-0-recommended_quantity": "10",
                "legs-0-entry_price_min": "2500",
            },
            follow=False,
        )
        self.assertEqual(eq_res.status_code, 302)
        created_eq = Recommendation.objects.get(title="Reliance Equity Without Underlying")
        self.assertEqual(created_eq.underlying_symbol, "RELIANCE")

        # Edit page hydrates leg instrument meta
        edit_res = client.get(
            reverse(
                "org_portal:recommendation_edit",
                kwargs={"organization_slug": self.org_alpha.slug, "rec_id": created_eq.id},
            )
        )
        self.assertEqual(edit_res.status_code, 200)
        self.assertContains(edit_res, str(eq_rel.id))

        # 3. Backend rejects incompatible instrument/category combinations
        bad_fut = client.post(
            create_url,
            {
                "title": "Invalid Equity Under Futures",
                "strategy_type": "BULLISH",
                "category": "FUTURES",
                "exchange": nfo.id,
                "validity": "INTRADAY",
                "risk_level": "MEDIUM",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "action": "save_draft",
                "legs-TOTAL_FORMS": "1",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "20",
                "legs-0-leg_number": "1",
                "legs-0-instrument": eq_rel.id,
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "NRML",
                "legs-0-quantity_type": "LOTS",
                "legs-0-recommended_quantity": "1",
                "legs-0-entry_price_min": "2500",
            },
        )
        self.assertEqual(bad_fut.status_code, 200)
        self.assertContains(bad_fut, "not compatible with Futures category.")
        self.assertFalse(Recommendation.objects.filter(title="Invalid Equity Under Futures").exists())

        bad_opt = client.post(
            create_url,
            {
                "title": "Invalid Futures Under Options",
                "strategy_type": "BULLISH",
                "category": "OPTIONS",
                "exchange": nfo.id,
                "validity": "INTRADAY",
                "risk_level": "MEDIUM",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "action": "save_draft",
                "legs-TOTAL_FORMS": "1",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "20",
                "legs-0-leg_number": "1",
                "legs-0-instrument": fut_rel.id,
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "NRML",
                "legs-0-quantity_type": "LOTS",
                "legs-0-recommended_quantity": "1",
                "legs-0-entry_price_min": "2500",
            },
        )
        self.assertEqual(bad_opt.status_code, 200)
        self.assertContains(bad_opt, "not compatible with Options category.")
        self.assertFalse(Recommendation.objects.filter(title="Invalid Futures Under Options").exists())

        # 4. Prefix ranking ('R' returns RELIANCE first) & BSE exchange isolation
        bse, _ = Exchange.objects.get_or_create(
            exchange_code="BSE", defaults={"exchange_name": "Bombay Stock Exchange"}
        )
        bse_eq, _ = Instrument.objects.get_or_create(
            exchange=bse,
            trading_symbol="500325",
            defaults={
                "underlying_symbol": "RELIANCE",
                "company_name": "RELIANCE INDUSTRIES LTD (BSE)",
                "instrument_type": Instrument.InstrumentType.EQ,
                "lot_size": 1,
                "is_active": True,
            },
        )
        r_nse = client.get(f"{search_url}?category=EQUITY&exchange=NSE&q=R&limit=5").json()
        self.assertTrue(any(r["id"] == eq_rel.id for r in r_nse["results"]))
        self.assertTrue(all(r["exchange_code"] == "NSE" for r in r_nse["results"]))

        r_bse = client.get(f"{search_url}?category=EQUITY&exchange=BSE&q=RELIANCE").json()
        self.assertTrue(any(r["id"] == bse_eq.id for r in r_bse["results"]))
        self.assertTrue(all(r["exchange_code"] == "BSE" for r in r_bse["results"]))

        # 5. Tab 3 DD MMM YYYY dates: saves properly, renders in DD MMM YYYY, rejects End < Start
        bad_dates = client.post(
            create_url,
            {
                "title": "Bad Date Range Equity",
                "category": "EQUITY",
                "equity_direction": "BUY",
                "exchange": nse.id,
                "entry_start": "15 Jan 2027",
                "entry_end": "07 Dec 2026",
                "risk_level": "MEDIUM",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "action": "save_draft",
                "legs-TOTAL_FORMS": "1",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "20",
                "legs-0-leg_number": "1",
                "legs-0-instrument": eq_rel.id,
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "CNC",
                "legs-0-quantity_type": "UNITS",
                "legs-0-recommended_quantity": "5",
                "legs-0-entry_price_min": "2500",
            },
        )
        self.assertEqual(bad_dates.status_code, 200)
        self.assertContains(bad_dates, "Entry window end cannot be earlier than entry start.")

        good_dates = client.post(
            create_url,
            {
                "title": "DD MMM YYYY Equity",
                "category": "EQUITY",
                "equity_direction": "BUY",
                "exchange": nse.id,
                "expiry_date": "31-Dec-2026",
                "entry_start": "07 Dec 2026",
                "entry_end": "15 Jan 2027",
                "risk_level": "MEDIUM",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "action": "save_draft",
                "legs-TOTAL_FORMS": "1",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "20",
                "legs-0-leg_number": "1",
                "legs-0-instrument": eq_rel.id,
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "CNC",
                "legs-0-quantity_type": "UNITS",
                "legs-0-recommended_quantity": "5",
                "legs-0-entry_price_min": "2500",
            },
            follow=False,
        )
        self.assertEqual(good_dates.status_code, 302)
        from datetime import timezone as dt_timezone
        from zoneinfo import ZoneInfo

        ist = ZoneInfo("Asia/Kolkata")
        rec_dates = Recommendation.objects.get(title="DD MMM YYYY Equity")
        self.assertIsNone(rec_dates.expiry_date)
        self.assertEqual(rec_dates.entry_start.astimezone(ist).strftime("%d %b %Y"), "07 Dec 2026")
        self.assertEqual(rec_dates.entry_end.astimezone(ist).strftime("%d %b %Y"), "15 Jan 2027")

        edit_dates_res = client.get(
            reverse(
                "org_portal:recommendation_edit",
                kwargs={"organization_slug": self.org_alpha.slug, "rec_id": rec_dates.id},
            )
        )
        self.assertContains(edit_dates_res, 'value="07 Dec 2026"')
        self.assertContains(edit_dates_res, 'value="15 Jan 2027"')
        self.assertNotContains(edit_dates_res, 'type="time"')
        self.assertContains(edit_dates_res, "24h HH:MM IST")

        # 6. 24-hour IST execution window times: reject 12h AM/PM & out-of-range, convert IST->UTC accurately
        bad_ampm = client.post(
            create_url,
            {
                "title": "Bad 12h Time Equity",
                "category": "EQUITY",
                "equity_direction": "BUY",
                "exchange": nse.id,
                "entry_start": "10 Dec 2026",
                "entry_start_time": "07:40 PM",
                "risk_level": "MEDIUM",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "action": "save_draft",
                "legs-TOTAL_FORMS": "1",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "20",
                "legs-0-leg_number": "1",
                "legs-0-instrument": eq_rel.id,
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "CNC",
                "legs-0-quantity_type": "UNITS",
                "legs-0-recommended_quantity": "5",
                "legs-0-entry_price_min": "2500",
            },
        )
        self.assertEqual(bad_ampm.status_code, 200)
        self.assertContains(bad_ampm, "24-hour HH:MM IST format")

        bad_ist_range = client.post(
            create_url,
            {
                "title": "Bad Same Day Time Order",
                "category": "EQUITY",
                "equity_direction": "BUY",
                "exchange": nse.id,
                "entry_start": "10 Dec 2026",
                "entry_start_time": "20:00",
                "entry_end": "10 Dec 2026",
                "entry_end_time": "19:30",
                "risk_level": "MEDIUM",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "action": "save_draft",
                "legs-TOTAL_FORMS": "1",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "20",
                "legs-0-leg_number": "1",
                "legs-0-instrument": eq_rel.id,
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "CNC",
                "legs-0-quantity_type": "UNITS",
                "legs-0-recommended_quantity": "5",
                "legs-0-entry_price_min": "2500",
            },
        )
        self.assertEqual(bad_ist_range.status_code, 200)
        self.assertContains(bad_ist_range, "Entry window end cannot be earlier than entry start.")

        good_ist = client.post(
            create_url,
            {
                "title": "IST 24h Window Equity",
                "category": "EQUITY",
                "equity_direction": "BUY",
                "exchange": nse.id,
                "entry_start": "10 Dec 2026",
                "entry_start_time": "19:40",
                "entry_end": "10 Dec 2026",
                "entry_end_time": "23:45",
                "risk_level": "MEDIUM",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "action": "save_draft",
                "legs-TOTAL_FORMS": "1",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "20",
                "legs-0-leg_number": "1",
                "legs-0-instrument": eq_rel.id,
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "CNC",
                "legs-0-quantity_type": "UNITS",
                "legs-0-recommended_quantity": "5",
                "legs-0-entry_price_min": "2500",
            },
            follow=False,
        )
        self.assertEqual(good_ist.status_code, 302)
        rec_ist = Recommendation.objects.get(title="IST 24h Window Equity")
        # 19:40 IST = 14:10 UTC, 23:45 IST = 18:15 UTC
        self.assertEqual(
            rec_ist.entry_start.astimezone(dt_timezone.utc).strftime("%Y-%m-%d %H:%M"),
            "2026-12-10 14:10",
        )
        self.assertEqual(
            rec_ist.entry_end.astimezone(dt_timezone.utc).strftime("%Y-%m-%d %H:%M"),
            "2026-12-10 18:15",
        )

        ist_edit_res = client.get(
            reverse(
                "org_portal:recommendation_edit",
                kwargs={"organization_slug": self.org_alpha.slug, "rec_id": rec_ist.id},
            )
        )
        self.assertContains(ist_edit_res, 'value="10 Dec 2026"')
        self.assertContains(ist_edit_res, 'value="19:40"')
        self.assertContains(ist_edit_res, 'value="23:45"')

        ist_detail_res = client.get(
            reverse(
                "org_portal:recommendation_detail",
                kwargs={"organization_slug": self.org_alpha.slug, "rec_id": rec_ist.id},
            )
        )
        self.assertContains(ist_detail_res, "<dt>Entry opens</dt><dd>10 Dec 2026 19:40 IST</dd>", html=True)
        self.assertContains(ist_detail_res, "<dt>Entry closes</dt><dd>10 Dec 2026 23:45 IST</dd>", html=True)

    def test_tab2_leg_details_lots_units_and_no_duplicate_target_sl(self):
        """
        Verify Tab 2 Leg Details:
        - Does NOT render leg-level target_price or stop_loss_price inputs.
        - Preserves Tab 3 target_value and stop_loss_value inputs.
        - Retains Qty Type (LOTS / UNITS), recommended_quantity, entry_price_min/max,
          leg_number, notes, and instrument picker.
        - Saves and reloads both LOTS and UNITS legs cleanly for Equity and Futures.
        """
        from apps.recommendations.models import Recommendation

        client = self._login_alpha(self.analyst)
        nse, _ = Exchange.objects.get_or_create(
            exchange_code="NSE", defaults={"exchange_name": "National Stock Exchange"}
        )
        eq_rel, _ = Instrument.objects.get_or_create(
            exchange=nse,
            trading_symbol="TCS",
            defaults={
                "underlying_symbol": "TCS",
                "company_name": "TATA CONSULTANCY SERVICES LTD",
                "instrument_type": Instrument.InstrumentType.EQ,
                "lot_size": 1,
                "is_active": True,
            },
        )
        nfo = Exchange.objects.get(exchange_code="NFO")
        fut_nifty, _ = Instrument.objects.get_or_create(
            exchange=nfo,
            trading_symbol="NIFTY26DECFUT",
            defaults={
                "underlying_symbol": "NIFTY",
                "company_name": "NIFTY DEC FUT",
                "instrument_type": Instrument.InstrumentType.FUT,
                "expiry_date": "2026-12-31",
                "lot_size": 75,
                "is_active": True,
            },
        )

        create_url = reverse(
            "org_portal:recommendation_create",
            kwargs={"organization_slug": self.org_alpha.slug},
        )
        get_res = client.get(create_url)
        self.assertEqual(get_res.status_code, 200)
        html = get_res.content.decode("utf-8")

        # Target Point / Stop-Loss Point are per-leg in Tab 2, removed from Tab 3
        self.assertIn('name="legs-0-target_price"', html)
        self.assertIn('name="legs-0-stop_loss_price"', html)
        self.assertIn('name="legs-__prefix__-target_price"', html)
        self.assertIn('name="legs-__prefix__-stop_loss_price"', html)

        # Tab 3 Estimated Capital remains; Target / Stop-Loss / Capital Source removed from Tab 3 UI
        self.assertNotIn('name="target_value"', html)
        self.assertNotIn('name="stop_loss_value"', html)
        self.assertIn('name="estimated_capital"', html)
        self.assertNotIn('name="capital_source"', html)

        # Tab 2 Qty Type (Lots & Units), Quantity, Entry Min/Max, Leg Number, Notes, Instrument Picker
        self.assertIn('data-qty-type-group', html)
        self.assertIn('data-qty-conversion', html)
        self.assertIn('data-seg-val="LOTS"', html)
        self.assertIn('data-seg-val="UNITS"', html)
        self.assertIn('name="legs-0-recommended_quantity"', html)
        self.assertIn('name="legs-0-entry_price_min"', html)
        self.assertIn('name="legs-0-entry_price_max"', html)
        self.assertIn('name="legs-0-leg_number"', html)
        self.assertIn('name="legs-0-notes"', html)
        self.assertIn('data-inst-picker', html)

        # Save Equity even if POST submits LOTS -> backend normalizes to UNITS (shares, no lots)
        res_eq = client.post(
            create_url,
            {
                "title": "TCS Lots Equity",
                "category": "EQUITY",
                "equity_direction": "BUY",
                "exchange": nse.id,
                "risk_level": "MEDIUM",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "target_value": "4200",
                "stop_loss_value": "3800",
                "action": "save_draft",
                "legs-TOTAL_FORMS": "1",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "20",
                "legs-0-leg_number": "1",
                "legs-0-instrument": eq_rel.id,
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "CNC",
                "legs-0-quantity_type": "LOTS",
                "legs-0-recommended_quantity": "3",
                "legs-0-entry_price_min": "3950",
                "legs-0-entry_price_max": "3980",
                "legs-0-notes": "Accumulate in range",
            },
            follow=False,
        )
        self.assertEqual(res_eq.status_code, 302)
        rec_eq = Recommendation.objects.get(title="TCS Lots Equity")
        leg_eq = rec_eq.legs.first()
        self.assertEqual(leg_eq.quantity_type, "UNITS")
        self.assertEqual(leg_eq.recommended_quantity, 3)
        self.assertEqual(leg_eq.notes, "Accumulate in range")
        self.assertEqual(float(rec_eq.target_value), 4200.0)
        self.assertEqual(float(rec_eq.stop_loss_value), 3800.0)

        detail_res = client.get(
            reverse(
                "org_portal:recommendation_detail",
                kwargs={"organization_slug": self.org_alpha.slug, "rec_id": rec_eq.id},
            )
        )
        self.assertEqual(detail_res.status_code, 200)
        detail_html = detail_res.content.decode("utf-8")
        self.assertIn("3 shares", detail_html)
        self.assertNotIn("3 LOTS", detail_html)

        # Save Futures with UNITS and verify reload
        res_fut = client.post(
            create_url,
            {
                "title": "Nifty Fut Units",
                "strategy_type": "BULLISH",
                "category": "FUTURES",
                "exchange": nfo.id,
                "validity": "INTRADAY",
                "expiry_date": "31-Dec-2026",
                "risk_level": "HIGH",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "target_value": "25500",
                "stop_loss_value": "24800",
                "action": "save_draft",
                "legs-TOTAL_FORMS": "1",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "20",
                "legs-0-leg_number": "1",
                "legs-0-instrument": fut_nifty.id,
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "NRML",
                "legs-0-quantity_type": "UNITS",
                "legs-0-recommended_quantity": "75",
                "legs-0-entry_price_min": "25000",
                "legs-0-entry_price_max": "25050",
                "legs-0-notes": "Breakout leg",
            },
            follow=False,
        )
        self.assertEqual(
            res_fut.status_code,
            302,
            f"form_errors={res_fut.context['form'].errors if res_fut.context else None}, "
            f"leg_errors={res_fut.context['leg_formset'].errors if res_fut.context else None}",
        )
        rec_fut = Recommendation.objects.get(title="Nifty Fut Units")
        leg_fut = rec_fut.legs.first()
        self.assertEqual(leg_fut.quantity_type, "UNITS")
        self.assertEqual(leg_fut.recommended_quantity, 75)

        edit_res = client.get(
            reverse(
                "org_portal:recommendation_edit",
                kwargs={"organization_slug": self.org_alpha.slug, "rec_id": rec_eq.id},
            )
        )
        self.assertEqual(edit_res.status_code, 200)
        edit_html = edit_res.content.decode("utf-8")
        self.assertIn('name="legs-0-target_price"', edit_html)
        self.assertIn('name="legs-0-stop_loss_price"', edit_html)
        self.assertNotIn('name="target_value"', edit_html)
        self.assertNotIn('name="stop_loss_value"', edit_html)
        self.assertIn("Accumulate in range", edit_html)
        self.assertIn('"quantity_unit": "shares"', edit_html)

        # Search API returns actual lot_size, quantity_unit, and requires_whole_lots
        search_url = reverse(
            "org_portal:workbench_instrument_search",
            kwargs={"organization_slug": self.org_alpha.slug},
        )
        eq_search = client.get(f"{search_url}?category=EQUITY&exchange=NSE&q=TCS").json()
        eq_item = next(r for r in eq_search["results"] if r["id"] == eq_rel.id)
        self.assertEqual(eq_item["lot_size"], 1)
        self.assertEqual(eq_item["quantity_unit"], "shares")
        self.assertFalse(eq_item["requires_whole_lots"])

        fut_search = client.get(f"{search_url}?category=FUTURES&exchange=NFO&q=NIFTY").json()
        fut_item = next(r for r in fut_search["results"] if r["id"] == fut_nifty.id)
        self.assertEqual(fut_item["lot_size"], 75)
        self.assertEqual(fut_item["quantity_unit"], "units")
        self.assertTrue(fut_item["requires_whole_lots"])

        # Backend rejects non-multiple UNITS for Futures where whole lots are required
        bad_units_fut = client.post(
            create_url,
            {
                "title": "Invalid Fractional Lot Units",
                "strategy_type": "BULLISH",
                "category": "FUTURES",
                "exchange": nfo.id,
                "validity": "INTRADAY",
                "expiry_date": "31-Dec-2026",
                "risk_level": "HIGH",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "action": "save_draft",
                "legs-TOTAL_FORMS": "1",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "20",
                "legs-0-leg_number": "1",
                "legs-0-instrument": fut_nifty.id,
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "NRML",
                "legs-0-quantity_type": "UNITS",
                "legs-0-recommended_quantity": "100",
                "legs-0-entry_price_min": "25000",
            },
        )
        self.assertEqual(bad_units_fut.status_code, 200)
        self.assertContains(bad_units_fut, "multiple of lot size (75)")
