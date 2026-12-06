"""Tests for .asv Instrument Master importer, dynamic workbench APIs, analysis/payoff engines, and tenant security."""
import json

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

    def _login_alpha(self, user: User) -> Client:
        client = Client()
        res = client.post(
            reverse("org_portal:login", kwargs={"organization_slug": self.org_alpha.slug}),
            {"email": user.email, "password": self.password},
            follow=True,
        )
        self.assertEqual(res.status_code, 200)
        return client

    def test_asv_importer_is_idempotent_and_preserves_exact_nse_data(self):
        bse_count_before = Instrument.objects.filter(exchange__exchange_code="BSE").count()
        stats1 = import_nse_asv_file()
        self.assertEqual(stats1["total_rows"], 224)
        self.assertEqual(stats1["underlyings_created"], 224)
        self.assertEqual(stats1["futures_created"], 683)

        # Re-run must update cleanly with zero duplicates
        stats2 = import_nse_asv_file()
        self.assertEqual(stats2["underlyings_created"], 0)
        self.assertEqual(stats2["futures_created"], 0)
        self.assertEqual(stats2["underlyings_updated"], 224)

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
        self.assertContains(create_res, "wi-underlying-autocomplete")
        self.assertContains(create_res, "wi-underlying-suggestions")
        self.assertContains(create_res, "wi-quote-summary-bar")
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
        rel_fut = Instrument.objects.get(exchange=nse, trading_symbol="RELIANCE-DEC-26-FUT")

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

        # 2. Index: submits with INDEX category, validity, and strategy_type
        res_idx = client.post(
            create_url,
            {
                "title": "NIFTY Index Bullish",
                "strategy_type": "BULLISH",
                "category": "INDEX",
                "underlying_symbol": "NIFTY",
                "exchange": nse.id,
                "validity": "INTRADAY",
                "risk_level": "LOW",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "action": "save_draft",
                "legs-TOTAL_FORMS": "1",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "20",
                "legs-0-leg_number": "1",
                "legs-0-instrument": nifty.id,
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "MIS",
                "legs-0-quantity_type": "UNITS",
                "legs-0-recommended_quantity": "1",
                "legs-0-entry_price_min": "24500",
            },
            follow=False,
        )
        self.assertEqual(res_idx.status_code, 302)
        self.assertEqual(
            Recommendation.objects.get(title="NIFTY Index Bullish").category,
            Recommendation.Category.INDEX,
        )

        # 3. Futures: enforces validity if omitted, succeeds when provided with expiry_date
        fut_missing = client.post(
            create_url,
            {
                "title": "Reliance Fut Missing Validity",
                "strategy_type": "BULLISH",
                "category": "FUTURES",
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
                "exchange": nse.id,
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
        self.assertEqual(res_fut.status_code, 302)

        # 4. Options: submits with OPTIONS category, validity, expiry_date
        opt_ce = Instrument.objects.create(
            exchange=nse,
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
                "exchange": nse.id,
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
