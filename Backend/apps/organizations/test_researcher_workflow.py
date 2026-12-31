"""Comprehensive tests for Public Research Analyst Directory & Researcher Workspace."""
from datetime import date
from decimal import Decimal

from django.contrib.auth.models import Permission
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.accounts.services import assign_role, ensure_default_role
from apps.audit.models import AdminAuditLog
from apps.configuration.models import SystemSetting
from apps.instruments.models import Exchange, Instrument
from apps.organizations.forms import RecommendationLegFormSet
from apps.organizations.models import OrganizationMembership
from apps.organizations.portal_utils import get_analyst_public_identifier
from apps.organizations.services import add_or_update_member, create_organization
from apps.recommendations.models import Recommendation, RecommendationHistory
from apps.research.models import ResearchArticle


@override_settings(
    OTP_USE_DJANGO_CACHE=True,
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    CELERY_TASK_ALWAYS_EAGER=True,
)
class ResearcherDirectoryAndWorkspaceTests(TestCase):
    def setUp(self):
        for role_name in (
            Role.RoleName.SUPER_ADMIN,
            Role.RoleName.ORG_ADMIN,
            Role.RoleName.ORG_MEMBER,
            Role.RoleName.ADMIN,
            Role.RoleName.RESEARCH_ANALYST,
            Role.RoleName.SUPPORT,
            Role.RoleName.USER,
        ):
            ensure_default_role(role_name)

        self.super_admin = User.objects.create_superuser(
            email="root@wiseinvestor.in",
            password="RootPassword!123",
            first_name="Platform",
            last_name="Root",
        )

        self.org_alpha = create_organization(
            name="Alpha Advisory",
            code="ALPHA",
            slug="alpha-advisory",
            description="SEBI-aligned equity and derivatives advisory.",
            created_by=self.super_admin,
            admin_email="admin@alpha.in",
            admin_first_name="Alpha",
            admin_last_name="Admin",
            admin_password="AlphaAdminPassword!123",
        )
        self.org_beta = create_organization(
            name="Beta Capital",
            code="BETA",
            slug="beta-capital",
            created_by=self.super_admin,
            admin_email="admin@beta.in",
            admin_first_name="Beta",
            admin_last_name="Admin",
            admin_password="BetaAdminPassword!123",
        )
        self.alpha_admin = User.objects.get(email="admin@alpha.in")

        # Two Research Analysts in Alpha
        self.analyst_a = User.objects.create_user(
            email="arjun.mehta@alpha.in",
            password="AnalystAPassword!123",
            first_name="Arjun",
            last_name="Mehta",
            mobile="+919876543210",
            is_verified=True,
            is_active=True,
        )
        self.analyst_a_mem, _ = add_or_update_member(
            organization=self.org_alpha,
            user=self.analyst_a,
            role_name=Role.RoleName.RESEARCH_ANALYST,
            invited_by=self.alpha_admin,
            is_active=True,
        )

        self.analyst_b = User.objects.create_user(
            email="priya.nair@alpha.in",
            password="AnalystBPassword!123",
            first_name="Priya",
            last_name="Nair",
            is_verified=True,
            is_active=True,
        )
        self.analyst_b_mem, _ = add_or_update_member(
            organization=self.org_alpha,
            user=self.analyst_b,
            role_name=Role.RoleName.RESEARCH_ANALYST,
            invited_by=self.alpha_admin,
            is_active=True,
        )

        # Inactive analyst in Alpha (must stay hidden from public directory)
        self.inactive_analyst = User.objects.create_user(
            email="inactive.analyst@alpha.in",
            password="InactivePassword!123",
            first_name="Hidden",
            last_name="Analyst",
            is_verified=True,
            is_active=True,
        )
        self.inactive_mem, _ = add_or_update_member(
            organization=self.org_alpha,
            user=self.inactive_analyst,
            role_name=Role.RoleName.RESEARCH_ANALYST,
            invited_by=self.alpha_admin,
            is_active=False,
        )

        # Subscriber / ORG_MEMBER and SUPPORT in Alpha
        self.member_user = User.objects.create_user(
            email="subscriber@alpha.in",
            password="SubscriberPassword!123",
            first_name="Regular",
            last_name="Subscriber",
            is_verified=True,
            is_active=True,
        )
        assign_role(self.member_user, Role.RoleName.USER)
        add_or_update_member(
            organization=self.org_alpha,
            user=self.member_user,
            role_name=Role.RoleName.ORG_MEMBER,
            invited_by=self.alpha_admin,
            is_active=True,
        )

        self.support_user = User.objects.create_user(
            email="support@alpha.in",
            password="SupportPassword!123",
            first_name="Support",
            last_name="Agent",
            is_verified=True,
            is_active=True,
        )
        add_or_update_member(
            organization=self.org_alpha,
            user=self.support_user,
            role_name=Role.RoleName.SUPPORT,
            invited_by=self.alpha_admin,
            is_active=True,
        )

        # Analyst in Beta (for cross-org isolation checks)
        self.beta_analyst = User.objects.create_user(
            email="beta.analyst@beta.in",
            password="BetaAnalystPassword!123",
            first_name="Rohan",
            last_name="Kapoor",
            is_verified=True,
            is_active=True,
        )
        self.beta_analyst_mem, _ = add_or_update_member(
            organization=self.org_beta,
            user=self.beta_analyst,
            role_name=Role.RoleName.RESEARCH_ANALYST,
            is_active=True,
        )

        # Exchanges & Instruments
        self.nfo, _ = Exchange.objects.get_or_create(
            exchange_code="NFO",
            defaults={"exchange_name": "NSE Futures & Options"},
        )
        self.nse, _ = Exchange.objects.get_or_create(
            exchange_code="NSE",
            defaults={"exchange_name": "National Stock Exchange"},
        )
        self.reliance_eq = Instrument.objects.create(
            exchange=self.nse,
            instrument_token="NSE-RELIANCE",
            trading_symbol="RELIANCE",
            underlying_symbol="RELIANCE",
            instrument_type=Instrument.InstrumentType.EQ,
            segment="NSE-EQ",
            lot_size=1,
            tick_size=Decimal("0.0500"),
        )
        self.nifty_ce_buy = Instrument.objects.create(
            exchange=self.nfo,
            instrument_token="NFO-24500CE",
            trading_symbol="NIFTY26NOV24500CE",
            underlying_symbol="NIFTY",
            instrument_type=Instrument.InstrumentType.CE,
            segment="NFO-OPT",
            expiry_date=date(2026, 11, 26),
            strike_price=Decimal("24500.00"),
            option_type="CE",
            lot_size=25,
            tick_size=Decimal("0.0500"),
        )
        self.nifty_ce_sell = Instrument.objects.create(
            exchange=self.nfo,
            instrument_token="NFO-24700CE",
            trading_symbol="NIFTY26NOV24700CE",
            underlying_symbol="NIFTY",
            instrument_type=Instrument.InstrumentType.CE,
            segment="NFO-OPT",
            expiry_date=date(2026, 11, 26),
            strike_price=Decimal("24700.00"),
            option_type="CE",
            lot_size=25,
            tick_size=Decimal("0.0500"),
        )

    def _login_web(self, org_slug: str, email: str, password: str, next_url: str = "") -> tuple[Client, object]:
        client = Client()
        payload = {"email": email, "password": password}
        if next_url:
            payload["next"] = next_url
        res = client.post(f"/o/{org_slug}/login/", payload)
        return client, res

    def test_public_directory_and_profile_filtering_and_privacy(self):
        # Create one published article and one draft article for Analyst A
        ResearchArticle.objects.create(
            organization=self.org_alpha,
            title="Alpha Q4 Nifty Playbook",
            summary="Public market outlook summary",
            body="Detailed report body",
            author=self.analyst_a,
            visibility=ResearchArticle.Visibility.FREE,
            status=ResearchArticle.Status.PUBLISHED,
        )
        ResearchArticle.objects.create(
            organization=self.org_alpha,
            title="Secret Unpublished Note",
            summary="Should never leak publicly",
            body="Private",
            author=self.analyst_a,
            visibility=ResearchArticle.Visibility.FREE,
            status=ResearchArticle.Status.DRAFT,
        )

        anon = Client()
        dir_res = anon.get("/o/alpha-advisory/analysts/")
        self.assertEqual(dir_res.status_code, 200)
        # Only active Alpha analysts shown
        self.assertContains(dir_res, "Arjun Mehta")
        self.assertContains(dir_res, "Priya Nair")
        self.assertNotContains(dir_res, "Hidden Analyst")
        self.assertNotContains(dir_res, "Regular Subscriber")
        self.assertNotContains(dir_res, "Support Agent")
        self.assertNotContains(dir_res, "Alpha Admin")
        self.assertNotContains(dir_res, "Rohan Kapoor")
        # Sensitive fields never leaked
        self.assertNotContains(dir_res, "arjun.mehta@alpha.in")
        self.assertNotContains(dir_res, "+919876543210")

        # Platform-wide public directory /analysts/
        plat_res = anon.get("/analysts/")
        self.assertEqual(plat_res.status_code, 200)
        self.assertContains(plat_res, "Arjun Mehta")
        self.assertContains(plat_res, "Rohan Kapoor")
        self.assertNotContains(plat_res, "arjun.mehta@alpha.in")

        # Analyst A public profile page
        a_slug = get_analyst_public_identifier(self.analyst_a_mem)
        prof_res = anon.get(f"/o/alpha-advisory/analysts/{a_slug}/")
        self.assertEqual(prof_res.status_code, 200)
        self.assertContains(prof_res, "Arjun Mehta")
        self.assertContains(prof_res, "Alpha Q4 Nifty Playbook")
        self.assertNotContains(prof_res, "Secret Unpublished Note")
        self.assertNotContains(prof_res, "arjun.mehta@alpha.in")
        self.assertContains(
            prof_res,
            "/o/alpha-advisory/login/?next=/o/alpha-advisory/dashboard/",
        )

        # Inactive analyst profile and cross-org analyst identifier return 404
        inactive_slug = get_analyst_public_identifier(self.inactive_mem)
        self.assertEqual(anon.get(f"/o/alpha-advisory/analysts/{inactive_slug}/").status_code, 404)
        beta_slug = get_analyst_public_identifier(self.beta_analyst_mem)
        self.assertEqual(anon.get(f"/o/alpha-advisory/analysts/{beta_slug}/").status_code, 404)

    def test_login_next_redirect_and_role_access_control(self):
        # Logged-out researcher opening workspace is redirected to org login with ?next=
        anon = Client()
        ws_redirect = anon.get("/o/alpha-advisory/workspace/")
        self.assertEqual(ws_redirect.status_code, 302)
        self.assertEqual(
            ws_redirect.url,
            "/o/alpha-advisory/login/?next=%2Fo%2Falpha-advisory%2Fworkspace%2F",
        )

        # Researcher logging in with next preserves destination
        analyst_client, login_res = self._login_web(
            "alpha-advisory",
            "arjun.mehta@alpha.in",
            "AnalystAPassword!123",
            next_url="/o/alpha-advisory/workspace/",
        )
        self.assertEqual(login_res.status_code, 302)
        self.assertEqual(login_res.url, "/o/alpha-advisory/workspace/")

        # Direct org login without next also lands Research Analyst on workspace
        direct_client, direct_res = self._login_web(
            "alpha-advisory",
            "arjun.mehta@alpha.in",
            "AnalystAPassword!123",
        )
        self.assertEqual(direct_res.status_code, 302)
        self.assertEqual(direct_res.url, "/o/alpha-advisory/dashboard/")

        # Sidebar shows Dashboard, Recommendations, Research Analysts, Research — NOT My Workspace/Admin Management/Settings/Audit
        ws_page = analyst_client.get("/o/alpha-advisory/dashboard/")
        self.assertEqual(ws_page.status_code, 200)
        self.assertContains(ws_page, "/o/alpha-advisory/dashboard/")
        self.assertContains(ws_page, "/o/alpha-advisory/recommendations/")
        self.assertContains(ws_page, "/o/alpha-advisory/analysts/")
        self.assertContains(ws_page, "/o/alpha-advisory/research/")
        self.assertNotContains(ws_page, "/o/alpha-advisory/members/")
        self.assertNotContains(ws_page, "/o/alpha-advisory/settings/")
        self.assertNotContains(ws_page, "/o/alpha-advisory/audit/")

        # Unauthorized roles (ORG_MEMBER, SUPPORT) and cross-org users are blocked (403)
        sub_client, _ = self._login_web(
            "alpha-advisory", "subscriber@alpha.in", "SubscriberPassword!123"
        )
        self.assertEqual(sub_client.get("/o/alpha-advisory/workspace/").status_code, 403)
        self.assertEqual(sub_client.get("/o/alpha-advisory/recommendations/create/").status_code, 403)

        sup_client, _ = self._login_web(
            "alpha-advisory", "support@alpha.in", "SupportPassword!123"
        )
        self.assertEqual(sup_client.get("/o/alpha-advisory/workspace/").status_code, 403)
        self.assertEqual(sup_client.get("/o/alpha-advisory/recommendations/create/").status_code, 403)

        # Beta analyst cannot open Alpha workspace
        self.assertEqual(
            analyst_client.get("/o/beta-capital/workspace/").status_code,
            403,
        )

    def test_single_leg_multi_leg_authoring_validation_and_version_history(self):
        client_a, _ = self._login_web(
            "alpha-advisory", "arjun.mehta@alpha.in", "AnalystAPassword!123"
        )

        # 1. Single-leg draft creation auto-generates REC-* code
        single_res = client_a.post(
            "/o/alpha-advisory/recommendations/create/",
            {
                "title": "Reliance Breakout Swing",
                "description": "Strong volume breakout above 2900.",
                "strategy_type": "BULLISH",
                "category": "EQUITY",
                "underlying_symbol": "reliance",
                "exchange": str(self.nse.id),
                "target_value": "3120.00",
                "stop_loss_value": "2820.00",
                "risk_level": "MEDIUM",
                "estimated_capital": "50000.00",
                "capital_source": "Cash Equity",
                "validity": "SWING",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "submit_action": "draft",
                "legs-TOTAL_FORMS": "1",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "1000",
                "legs-0-leg_number": "1",
                "legs-0-instrument": str(self.reliance_eq.id),
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "CNC",
                "legs-0-quantity_type": "UNITS",
                "legs-0-recommended_quantity": "15",
                "legs-0-entry_price_min": "2895.00",
                "legs-0-entry_price_max": "2910.00",
                "legs-0-target_price": "3120.00",
                "legs-0-stop_loss_price": "2820.00",
                "legs-0-notes": "Enter in 2 tranches",
            },
        )
        self.assertEqual(single_res.status_code, 302)
        rec_single = Recommendation.objects.get(title="Reliance Breakout Swing")
        self.assertTrue(rec_single.recommendation_code.startswith("REC-"))
        self.assertEqual(rec_single.underlying_symbol, "RELIANCE")
        self.assertEqual(rec_single.status, Recommendation.Status.DRAFT)
        self.assertEqual(rec_single.legs.count(), 1)

        # 2. Non-JS "+ Add Leg" fallback preserves entered values and adds extra row
        add_leg_res = client_a.post(
            "/o/alpha-advisory/recommendations/create/",
            {
                "title": "NIFTY Bull Call Spread",
                "underlying_symbol": "NIFTY",
                "exchange": str(self.nfo.id),
                "strategy_type": "BULLISH",
                "category": "OPTIONS",
                "risk_level": "LOW",
                "validity": "POSITIONAL",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "add_leg": "1",
                "legs-TOTAL_FORMS": "1",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "1000",
                "legs-0-leg_number": "1",
                "legs-0-instrument": str(self.nifty_ce_buy.id),
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "NRML",
                "legs-0-quantity_type": "LOTS",
                "legs-0-recommended_quantity": "2",
            },
        )
        self.assertEqual(add_leg_res.status_code, 200)
        self.assertContains(add_leg_res, "NIFTY Bull Call Spread")
        self.assertContains(add_leg_res, 'name="legs-TOTAL_FORMS" value="2"')

        # 3. Validation error (entry_price_min > entry_price_max) rejects cleanly & preserves inputs
        bad_res = client_a.post(
            "/o/alpha-advisory/recommendations/create/",
            {
                "title": "Invalid Range Strategy",
                "underlying_symbol": "NIFTY",
                "exchange": str(self.nfo.id),
                "strategy_type": "BULLISH",
                "category": "OPTIONS",
                "risk_level": "MEDIUM",
                "validity": "INTRADAY",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "submit_action": "draft",
                "legs-TOTAL_FORMS": "1",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "1000",
                "legs-0-leg_number": "1",
                "legs-0-instrument": str(self.nifty_ce_buy.id),
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "NRML",
                "legs-0-quantity_type": "LOTS",
                "legs-0-recommended_quantity": "1",
                "legs-0-entry_price_min": "200.00",
                "legs-0-entry_price_max": "150.00",
            },
        )
        self.assertEqual(bad_res.status_code, 200)
        self.assertContains(bad_res, "Entry price max cannot be lower than entry price min.")
        self.assertContains(bad_res, "Invalid Range Strategy")
        self.assertFalse(Recommendation.objects.filter(title="Invalid Range Strategy").exists())

        # 4. Enforce BR-002 max legs from SystemSetting
        SystemSetting.objects.create(
            organization=self.org_alpha,
            setting_key="max_recommendation_legs",
            setting_value={"value": 2},
        )
        too_many_res = client_a.post(
            "/o/alpha-advisory/recommendations/create/",
            {
                "title": "Too Many Legs",
                "underlying_symbol": "NIFTY",
                "exchange": str(self.nfo.id),
                "strategy_type": "CUSTOM",
                "category": "OPTIONS",
                "risk_level": "MEDIUM",
                "validity": "INTRADAY",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "submit_action": "draft",
                "legs-TOTAL_FORMS": "3",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "1000",
                "legs-0-leg_number": "1",
                "legs-0-instrument": str(self.nifty_ce_buy.id),
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "NRML",
                "legs-0-quantity_type": "LOTS",
                "legs-0-recommended_quantity": "1",
                "legs-1-leg_number": "2",
                "legs-1-instrument": str(self.nifty_ce_sell.id),
                "legs-1-transaction_type": "SELL",
                "legs-1-product_type": "NRML",
                "legs-1-quantity_type": "LOTS",
                "legs-1-recommended_quantity": "1",
                "legs-2-leg_number": "3",
                "legs-2-instrument": str(self.reliance_eq.id),
                "legs-2-transaction_type": "BUY",
                "legs-2-product_type": "CNC",
                "legs-2-quantity_type": "UNITS",
                "legs-2-recommended_quantity": "5",
            },
        )
        self.assertEqual(too_many_res.status_code, 200)
        self.assertContains(too_many_res, "cannot exceed 2 legs")

        # 5. Valid 2-leg Bull Call Spread creation
        multi_res = client_a.post(
            "/o/alpha-advisory/recommendations/create/",
            {
                "title": "NIFTY Bull Call Spread",
                "description": "Defined risk bullish spread.",
                "strategy_type": "BULLISH",
                "category": "OPTIONS",
                "underlying_symbol": "NIFTY",
                "exchange": str(self.nfo.id),
                "expiry_date": "2026-11-26",
                "target_value": "180.00",
                "stop_loss_value": "60.00",
                "risk_level": "LOW",
                "validity": "POSITIONAL",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "submit_action": "draft",
                "legs-TOTAL_FORMS": "2",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "1000",
                "legs-0-leg_number": "1",
                "legs-0-instrument": str(self.nifty_ce_buy.id),
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "NRML",
                "legs-0-quantity_type": "LOTS",
                "legs-0-recommended_quantity": "2",
                "legs-0-entry_price_min": "140.00",
                "legs-0-entry_price_max": "145.00",
                "legs-1-leg_number": "2",
                "legs-1-instrument": str(self.nifty_ce_sell.id),
                "legs-1-transaction_type": "SELL",
                "legs-1-product_type": "NRML",
                "legs-1-quantity_type": "LOTS",
                "legs-1-recommended_quantity": "2",
                "legs-1-entry_price_min": "70.00",
                "legs-1-entry_price_max": "75.00",
            },
        )
        self.assertEqual(multi_res.status_code, 302)
        spread = Recommendation.objects.get(title="NIFTY Bull Call Spread")
        self.assertEqual(spread.legs.count(), 2)
        self.assertEqual(spread.version, 1)

        # 6. Edit draft -> increments version and records immutable RecommendationHistory
        edit_res = client_a.post(
            f"/o/alpha-advisory/recommendations/{spread.id}/edit/",
            {
                "title": "NIFTY Bull Call Spread Revised",
                "description": "Adjusted target upward.",
                "strategy_type": "BULLISH",
                "category": "OPTIONS",
                "underlying_symbol": "NIFTY",
                "exchange": str(self.nfo.id),
                "expiry_date": "2026-11-26",
                "target_value": "200.00",
                "stop_loss_value": "60.00",
                "risk_level": "LOW",
                "validity": "POSITIONAL",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "change_reason": "Widened target based on IV expansion",
                "submit_action": "save",
                "legs-TOTAL_FORMS": "2",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "1000",
                "legs-0-leg_number": "1",
                "legs-0-instrument": str(self.nifty_ce_buy.id),
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "NRML",
                "legs-0-quantity_type": "LOTS",
                "legs-0-recommended_quantity": "2",
                "legs-1-leg_number": "2",
                "legs-1-instrument": str(self.nifty_ce_sell.id),
                "legs-1-transaction_type": "SELL",
                "legs-1-product_type": "NRML",
                "legs-1-quantity_type": "LOTS",
                "legs-1-recommended_quantity": "2",
            },
        )
        self.assertEqual(edit_res.status_code, 302)
        spread.refresh_from_db()
        self.assertEqual(spread.version, 2)
        self.assertEqual(spread.title, "NIFTY Bull Call Spread Revised")
        history = RecommendationHistory.objects.get(recommendation=spread, version_number=2)
        self.assertEqual(history.change_reason, "Widened target based on IV expansion")
        self.assertEqual(history.changed_by, self.analyst_a)

        history_page = client_a.get(
            f"/o/alpha-advisory/recommendations/{spread.id}/history/"
        )
        self.assertEqual(history_page.status_code, 200)
        self.assertContains(history_page, "Widened target based on IV expansion")
        self.assertContains(history_page, "v2")

    def test_investor_quantity_new_ra_draft_without_fixed_quantity(self):
        client_a, _ = self._login_web("alpha-advisory", "arjun.mehta@alpha.in", "AnalystAPassword!123")
        url = "/o/alpha-advisory/recommendations/create/"
        self.assertContains(client_a.get(url), 'name="investor_defined_quantity" value="1"')
        payload = self._edit_payload("Investor-sized fixture", extra={"submit_action":"draft", "investor_defined_quantity":"1"})
        payload.pop("legs-0-recommended_quantity")
        result = client_a.post(url, payload)
        self.assertEqual(result.status_code, 302)
        rec = Recommendation.objects.get(title="Investor-sized fixture")
        self.assertTrue(rec.investor_defined_quantity)
        self.assertEqual(rec.legs.get().recommended_quantity, 1)
        self.assertEqual(rec.status, Recommendation.Status.DRAFT)
        self.assertFalse(self._create_draft_via_web(client_a, "alpha-advisory", "Legacy fixed fixture").investor_defined_quantity)

    def test_auto_publish_policy(self):
        from apps.configuration.models import SystemSetting

        client_a, _ = self._login_web(
            "alpha-advisory", "arjun.mehta@alpha.in", "AnalystAPassword!123"
        )
        client_admin, _ = self._login_web(
            "alpha-advisory", "admin@alpha.in", "AlphaAdminPassword!123"
        )
        settings_url = "/o/alpha-advisory/settings/"
        toggle = {"action": "auto_publish", "enabled": "on"}
        self.assertFalse(SystemSetting.auto_publish_enabled(self.org_alpha))
        self.assertContains(client_admin.get(settings_url), 'aria-checked="false"')
        client_a.post(settings_url, toggle)
        self.assertFalse(SystemSetting.auto_publish_enabled(self.org_alpha))
        self.assertEqual(client_admin.post(settings_url, toggle).status_code, 302)
        self.assertTrue(SystemSetting.auto_publish_enabled(self.org_alpha))
        self.assertFalse(SystemSetting.auto_publish_enabled(self.org_beta))
        self.assertContains(client_admin.get(settings_url), 'aria-checked="true"')
        base = "/o/alpha-advisory/recommendations/"
        self.assertContains(client_a.get(base + "create/"), "Save & Publish")
        live = self._create_draft_via_web(client_a, "alpha-advisory", "Direct from form", submit_action="publish")
        self.assertEqual(live.status, "PUBLISHED")
        for title, marker, expected in [("Live demo", "1", "PUBLISHED"), ("Old tab", "", "REVIEW"),
                                         ("Disabled", "1", "REVIEW")]:
            rec = self._create_draft_via_web(client_a, "alpha-advisory", title)
            self.assertEqual(rec.status, "DRAFT")
            url = f"{base}{rec.pk}/"
            self.assertContains(client_a.get(url), "Publish now")
            if title == "Disabled":
                client_admin.post(settings_url, dict(toggle, enabled="off"))
                self.assertFalse(SystemSetting.auto_publish_enabled(self.org_alpha))
            client_a.post(url + "transition/", {"target_status": "REVIEW", "auto_publish": marker})
            rec.refresh_from_db()
            self.assertEqual(rec.status, expected)
            if expected == "PUBLISHED":
                self.assertIsNotNone(rec.published_at)
                self.assertTrue(rec.history.filter(change_reason__startswith="Auto-published").exists())

    def test_cross_researcher_isolation_workflow_approval_and_flutter_api_visibility(self):
        client_a, _ = self._login_web(
            "alpha-advisory", "arjun.mehta@alpha.in", "AnalystAPassword!123"
        )
        client_b, _ = self._login_web(
            "alpha-advisory", "priya.nair@alpha.in", "AnalystBPassword!123"
        )
        client_admin, _ = self._login_web(
            "alpha-advisory", "admin@alpha.in", "AlphaAdminPassword!123"
        )
        client_beta, _ = self._login_web(
            "beta-capital", "beta.analyst@beta.in", "BetaAnalystPassword!123"
        )

        # Analyst A creates a DRAFT recommendation
        client_a.post(
            "/o/alpha-advisory/recommendations/create/",
            {
                "title": "Alpha Secret Draft Call",
                "underlying_symbol": "RELIANCE",
                "exchange": str(self.nse.id),
                "strategy_type": "BULLISH",
                "category": "EQUITY",
                "risk_level": "MEDIUM",
                "validity": "INTRADAY",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "submit_action": "draft",
                "legs-TOTAL_FORMS": "1",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "1000",
                "legs-0-leg_number": "1",
                "legs-0-instrument": str(self.reliance_eq.id),
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "MIS",
                "legs-0-quantity_type": "UNITS",
                "legs-0-recommended_quantity": "10",
            },
        )
        rec = Recommendation.objects.get(title="Alpha Secret Draft Call")

        # Analyst B in same org CANNOT see Analyst A's draft or access detail/edit/transition/history
        ws_b = client_b.get("/o/alpha-advisory/workspace/")
        self.assertNotContains(ws_b, rec.recommendation_code)
        recs_b = client_b.get("/o/alpha-advisory/recommendations/")
        self.assertNotContains(recs_b, rec.recommendation_code)
        self.assertEqual(
            client_b.get(f"/o/alpha-advisory/recommendations/{rec.id}/").status_code, 403
        )
        self.assertEqual(
            client_b.get(f"/o/alpha-advisory/recommendations/{rec.id}/edit/").status_code, 403
        )
        self.assertEqual(
            client_b.post(
                f"/o/alpha-advisory/recommendations/{rec.id}/transition/",
                {"target_status": "REVIEW"},
            ).status_code,
            403,
        )
        self.assertEqual(
            client_b.get(f"/o/alpha-advisory/recommendations/{rec.id}/history/").status_code, 403
        )

        # Cross-org Beta Analyst gets 404
        self.assertEqual(
            client_beta.get(f"/o/beta-capital/recommendations/{rec.id}/").status_code, 404
        )

        # Analyst A CANNOT directly publish DRAFT -> PUBLISHED (requires approval)
        self_pub = client_a.post(
            f"/o/alpha-advisory/recommendations/{rec.id}/transition/",
            {"target_status": "PUBLISHED"},
        )
        self.assertEqual(self_pub.status_code, 403)
        rec.refresh_from_db()
        self.assertEqual(rec.status, Recommendation.Status.DRAFT)

        # Analyst A submits DRAFT -> REVIEW
        submit_res = client_a.post(
            f"/o/alpha-advisory/recommendations/{rec.id}/transition/",
            {"target_status": "REVIEW", "reason": "Ready for org review"},
        )
        self.assertEqual(submit_res.status_code, 302)
        rec.refresh_from_db()
        self.assertEqual(rec.status, Recommendation.Status.REVIEW)

        # Analyst A still CANNOT self-approve REVIEW -> PUBLISHED
        self_approve = client_a.post(
            f"/o/alpha-advisory/recommendations/{rec.id}/transition/",
            {"target_status": "PUBLISHED"},
        )
        self.assertEqual(self_approve.status_code, 403)

        # Subscriber API does NOT expose DRAFT or REVIEW recommendation
        api_sub = APIClient()
        api_sub.force_authenticate(user=self.member_user)
        sub_list_before = api_sub.get(reverse("recommendations:recommendation-list"))
        self.assertEqual(sub_list_before.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [item["id"] for item in sub_list_before.data["results"]],
            [],
        )

        # Org Admin sees REVIEW item and approves REVIEW -> PUBLISHED
        admin_queue = client_admin.get("/o/alpha-advisory/recommendations/?status=REVIEW")
        self.assertEqual(admin_queue.status_code, 200)
        self.assertContains(admin_queue, rec.recommendation_code)

        approve_res = client_admin.post(
            f"/o/alpha-advisory/recommendations/{rec.id}/transition/",
            {"target_status": "PUBLISHED", "reason": "Compliance approved"},
        )
        self.assertEqual(approve_res.status_code, 302)
        rec.refresh_from_db()
        self.assertEqual(rec.status, Recommendation.Status.PUBLISHED)
        self.assertIsNotNone(rec.published_at)

        # Public researcher profile now shows the published suggestion
        a_slug = get_analyst_public_identifier(self.analyst_a_mem)
        public_prof = Client().get(f"/o/alpha-advisory/analysts/{a_slug}/")
        self.assertContains(public_prof, rec.recommendation_code)
        self.assertContains(public_prof, "Alpha Secret Draft Call")

        # Flutter subscriber API GET /api/v1/recommendations/ & detail now retrieve it!
        sub_list_after = api_sub.get(reverse("recommendations:recommendation-list"))
        self.assertEqual(sub_list_after.status_code, status.HTTP_200_OK)
        self.assertEqual(len(sub_list_after.data["results"]), 1)
        self.assertEqual(
            sub_list_after.data["results"][0]["recommendation_code"],
            rec.recommendation_code,
        )

        sub_detail = api_sub.get(
            reverse("recommendations:recommendation-detail", kwargs={"rec_id": rec.id})
        )
        self.assertEqual(sub_detail.status_code, status.HTTP_200_OK)
        self.assertEqual(sub_detail.data["data"]["recommendation_code"], rec.recommendation_code)
        self.assertEqual(len(sub_detail.data["data"]["legs"]), 1)

        # Analyst marks PUBLISHED -> CLOSED, then edit is blocked (immutable)
        close_res = client_a.post(
            f"/o/alpha-advisory/recommendations/{rec.id}/transition/",
            {"target_status": "CLOSED", "reason": "Target achieved"},
        )
        self.assertEqual(close_res.status_code, 302)
        rec.refresh_from_db()
        self.assertEqual(rec.status, Recommendation.Status.CLOSED)
        closed_edit = client_a.get(f"/o/alpha-advisory/recommendations/{rec.id}/edit/")
        self.assertEqual(closed_edit.status_code, 302)
        self.assertEqual(closed_edit.url, f"/o/alpha-advisory/recommendations/{rec.id}/")

    def test_additional_edge_cases_zero_legs_withdraw_and_plan_validation(self):
        client_a, _ = self._login_web(
            "alpha-advisory", "arjun.mehta@alpha.in", "AnalystAPassword!123"
        )

        # 1. Zero legs rejected (BR-001) and PLAN visibility without plan code rejected
        zero_leg_res = client_a.post(
            "/o/alpha-advisory/recommendations/create/",
            {
                "title": "Zero Leg Attempt",
                "underlying_symbol": "NIFTY",
                "exchange": str(self.nfo.id),
                "strategy_type": "BULLISH",
                "category": "OPTIONS",
                "risk_level": "HIGH",
                "validity": "INTRADAY",
                "recommendation_type": "LIVE",
                "visibility": "PLAN",
                "required_plan_code": "",
                "entry_start": "2026-11-26T12:00",
                "entry_end": "2026-11-26T10:00",
                "submit_action": "draft",
                "legs-TOTAL_FORMS": "1",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "1000",
                "legs-0-leg_number": "1",
                "legs-0-instrument": "",
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "NRML",
                "legs-0-quantity_type": "LOTS",
                "legs-0-recommended_quantity": "1",
            },
        )
        self.assertEqual(zero_leg_res.status_code, 200)
        self.assertContains(zero_leg_res, "Entry window end cannot be earlier than entry start.")
        self.assertFalse(Recommendation.objects.filter(title="Zero Leg Attempt").exists())

        # 2. Create & submit directly for review, then withdraw to draft and edit
        direct_review_res = client_a.post(
            "/o/alpha-advisory/recommendations/create/",
            {
                "title": "Direct Review Strategy",
                "underlying_symbol": "RELIANCE",
                "exchange": str(self.nse.id),
                "strategy_type": "BULLISH",
                "category": "EQUITY",
                "risk_level": "LOW",
                "validity": "POSITIONAL",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "submit_action": "review",
                "legs-TOTAL_FORMS": "1",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "1000",
                "legs-0-leg_number": "1",
                "legs-0-instrument": str(self.reliance_eq.id),
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "CNC",
                "legs-0-quantity_type": "UNITS",
                "legs-0-recommended_quantity": "5",
            },
        )
        self.assertEqual(direct_review_res.status_code, 302)
        rec = Recommendation.objects.get(title="Direct Review Strategy")
        self.assertEqual(rec.status, Recommendation.Status.REVIEW)

        # Direct edit while in REVIEW is blocked for analyst until withdrawn
        blocked_edit = client_a.get(f"/o/alpha-advisory/recommendations/{rec.id}/edit/")
        self.assertEqual(blocked_edit.status_code, 302)

        # Withdraw REVIEW -> DRAFT, then edit works
        withdraw_res = client_a.post(
            f"/o/alpha-advisory/recommendations/{rec.id}/transition/",
            {"target_status": "DRAFT", "reason": "Need to refine target"},
        )
        self.assertEqual(withdraw_res.status_code, 302)
        rec.refresh_from_db()
        self.assertEqual(rec.status, Recommendation.Status.DRAFT)
        self.assertEqual(client_a.get(f"/o/alpha-advisory/recommendations/{rec.id}/edit/").status_code, 200)

    def _create_draft_via_web(
        self,
        client: Client,
        org_slug: str,
        title: str,
        *,
        quantity: int = 10,
        submit_action: str = "draft",
    ) -> Recommendation:
        res = client.post(
            f"/o/{org_slug}/recommendations/create/",
            {
                "title": title,
                "description": "Structured equity idea.",
                "underlying_symbol": "RELIANCE",
                "exchange": str(self.nse.id),
                "strategy_type": "BULLISH",
                "category": "EQUITY",
                "risk_level": "MEDIUM",
                "validity": "POSITIONAL",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "submit_action": submit_action,
                "legs-TOTAL_FORMS": "1",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "1000",
                "legs-0-leg_number": "1",
                "legs-0-instrument": str(self.reliance_eq.id),
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "CNC",
                "legs-0-quantity_type": "UNITS",
                "legs-0-recommended_quantity": str(quantity),
            },
        )
        self.assertEqual(res.status_code, 302)
        return Recommendation.objects.get(title=title)

    def _edit_payload(
        self,
        title: str,
        *,
        quantity: int = 10,
        extra: dict | None = None,
    ) -> dict:
        payload = {
            "title": title,
            "description": "Updated rationale.",
            "underlying_symbol": "RELIANCE",
            "exchange": str(self.nse.id),
            "strategy_type": "BULLISH",
            "category": "EQUITY",
            "risk_level": "MEDIUM",
            "validity": "POSITIONAL",
            "recommendation_type": "LIVE",
            "visibility": "FREE",
            "change_reason": "Audit test edit",
            "submit_action": "save",
            "legs-TOTAL_FORMS": "1",
            "legs-INITIAL_FORMS": "0",
            "legs-MIN_NUM_FORMS": "1",
            "legs-MAX_NUM_FORMS": "1000",
            "legs-0-leg_number": "1",
            "legs-0-instrument": str(self.reliance_eq.id),
            "legs-0-transaction_type": "BUY",
            "legs-0-product_type": "CNC",
            "legs-0-quantity_type": "UNITS",
            "legs-0-recommended_quantity": str(quantity),
        }
        if extra:
            payload.update(extra)
        return payload

    def test_h1_researcher_cannot_edit_published_active_paused_but_draft_and_admin_work(self):
        client_a, _ = self._login_web(
            "alpha-advisory", "arjun.mehta@alpha.in", "AnalystAPassword!123"
        )
        client_admin, _ = self._login_web(
            "alpha-advisory", "admin@alpha.in", "AlphaAdminPassword!123"
        )

        # 1. Author CAN edit own DRAFT
        rec = self._create_draft_via_web(client_a, "alpha-advisory", "H1 Draft Strategy", quantity=10)
        self.assertEqual(
            client_a.get(f"/o/alpha-advisory/recommendations/{rec.id}/edit/").status_code,
            200,
        )
        draft_edit = client_a.post(
            f"/o/alpha-advisory/recommendations/{rec.id}/edit/",
            self._edit_payload("H1 Draft Strategy Edited", quantity=15),
        )
        self.assertEqual(draft_edit.status_code, 302)
        rec.refresh_from_db()
        self.assertEqual(rec.title, "H1 Draft Strategy Edited")
        self.assertEqual(rec.version, 2)
        self.assertEqual(rec.legs.first().recommended_quantity, 15)

        # 2. Submit DRAFT -> REVIEW, Org Admin approves REVIEW -> PUBLISHED
        self.assertEqual(
            client_a.post(
                f"/o/alpha-advisory/recommendations/{rec.id}/transition/",
                {"target_status": "REVIEW", "reason": "Submit for compliance"},
            ).status_code,
            302,
        )
        self.assertEqual(
            client_admin.post(
                f"/o/alpha-advisory/recommendations/{rec.id}/transition/",
                {"target_status": "PUBLISHED", "reason": "Approved"},
            ).status_code,
            302,
        )
        rec.refresh_from_db()
        self.assertEqual(rec.status, Recommendation.Status.PUBLISHED)
        published_version = rec.version

        # Edit affordance is hidden for non-approver on detail, workspace, and list
        detail_res = client_a.get(f"/o/alpha-advisory/recommendations/{rec.id}/")
        self.assertNotContains(detail_res, f"/o/alpha-advisory/recommendations/{rec.id}/edit/")
        ws_res = client_a.get("/o/alpha-advisory/workspace/")
        self.assertNotContains(ws_res, f"/o/alpha-advisory/recommendations/{rec.id}/edit/")
        list_res = client_a.get("/o/alpha-advisory/recommendations/")
        self.assertNotContains(list_res, f"/o/alpha-advisory/recommendations/{rec.id}/edit/")

        # 3. Author CANNOT edit PUBLISHED (GET redirects 302, crafted POST returns 403)
        self.assertEqual(
            client_a.get(f"/o/alpha-advisory/recommendations/{rec.id}/edit/").status_code,
            302,
        )
        forged_post = client_a.post(
            f"/o/alpha-advisory/recommendations/{rec.id}/edit/",
            self._edit_payload(
                "Tampered Published Title",
                quantity=999,
                extra={"status": "DRAFT", "recommendation_code": "FORGED-CODE"},
            ),
        )
        self.assertEqual(forged_post.status_code, 403)
        rec.refresh_from_db()
        self.assertEqual(rec.title, "H1 Draft Strategy Edited")
        self.assertEqual(rec.status, Recommendation.Status.PUBLISHED)
        self.assertEqual(rec.version, published_version)
        self.assertEqual(rec.legs.first().recommended_quantity, 15)

        # 4. Author CANNOT edit ACTIVE or PAUSED either
        self.assertEqual(
            client_a.post(
                f"/o/alpha-advisory/recommendations/{rec.id}/transition/",
                {"target_status": "ACTIVE", "reason": "Triggered"},
            ).status_code,
            302,
        )
        self.assertEqual(
            client_a.post(
                f"/o/alpha-advisory/recommendations/{rec.id}/edit/",
                self._edit_payload("Tampered Active Title", quantity=500),
            ).status_code,
            403,
        )

        self.assertEqual(
            client_a.post(
                f"/o/alpha-advisory/recommendations/{rec.id}/transition/",
                {"target_status": "PAUSED", "reason": "Volatility halt"},
            ).status_code,
            302,
        )
        rec.refresh_from_db()
        paused_version = rec.version
        self.assertEqual(
            client_a.post(
                f"/o/alpha-advisory/recommendations/{rec.id}/edit/",
                self._edit_payload("Tampered Paused Title", quantity=500),
            ).status_code,
            403,
        )

        # 5. ORG_ADMIN CAN edit PAUSED (or PUBLISHED/ACTIVE), recording history & audit log
        admin_edit = client_admin.post(
            f"/o/alpha-advisory/recommendations/{rec.id}/edit/",
            self._edit_payload("Admin Revised Paused Strategy", quantity=20),
        )
        self.assertEqual(admin_edit.status_code, 302)
        rec.refresh_from_db()
        self.assertEqual(rec.title, "Admin Revised Paused Strategy")
        self.assertEqual(rec.version, paused_version + 1)
        self.assertEqual(rec.legs.first().recommended_quantity, 20)
        self.assertTrue(
            RecommendationHistory.objects.filter(
                recommendation=rec, version_number=rec.version, changed_by=self.alpha_admin
            ).exists()
        )
        self.assertTrue(
            AdminAuditLog.objects.filter(
                organization=self.org_alpha,
                actor=self.alpha_admin,
                action="ORG_PORTAL_RECOMMENDATION_UPDATED",
                entity_id=str(rec.id),
            ).exists()
        )

        # 6. CLOSED and CANCELLED remain immutable even for ORG_ADMIN
        self.assertEqual(
            client_admin.post(
                f"/o/alpha-advisory/recommendations/{rec.id}/transition/",
                {"target_status": "CLOSED", "reason": "Final close"},
            ).status_code,
            302,
        )
        rec.refresh_from_db()
        closed_version = rec.version
        self.assertEqual(
            client_admin.post(
                f"/o/alpha-advisory/recommendations/{rec.id}/edit/",
                self._edit_payload("Edit Closed Attempt", quantity=99),
            ).status_code,
            302,
        )
        rec.refresh_from_db()
        self.assertEqual(rec.title, "Admin Revised Paused Strategy")
        self.assertEqual(rec.version, closed_version)

        draft_to_cancel = self._create_draft_via_web(
            client_a, "alpha-advisory", "H1 Cancel Strategy", quantity=5
        )
        self.assertEqual(
            client_a.post(
                f"/o/alpha-advisory/recommendations/{draft_to_cancel.id}/transition/",
                {"target_status": "CANCELLED", "reason": "No longer valid"},
            ).status_code,
            302,
        )
        draft_to_cancel.refresh_from_db()
        cancelled_version = draft_to_cancel.version
        self.assertEqual(
            client_admin.post(
                f"/o/alpha-advisory/recommendations/{draft_to_cancel.id}/edit/",
                self._edit_payload("Edit Cancelled Attempt", quantity=99),
            ).status_code,
            302,
        )
        draft_to_cancel.refresh_from_db()
        self.assertEqual(draft_to_cancel.title, "H1 Cancel Strategy")
        self.assertEqual(draft_to_cancel.version, cancelled_version)

    def _assert_all_workspace_endpoints_forbidden(
        self, client: Client, org_slug: str, rec_id: int
    ) -> None:
        self.assertEqual(client.get(f"/o/{org_slug}/workspace/").status_code, 403)
        self.assertEqual(client.get(f"/o/{org_slug}/recommendations/").status_code, 403)
        self.assertEqual(client.get(f"/o/{org_slug}/recommendations/create/").status_code, 403)
        self.assertEqual(
            client.post(f"/o/{org_slug}/recommendations/create/", {"title": "Denied"}).status_code,
            403,
        )
        self.assertEqual(
            client.get(f"/o/{org_slug}/recommendations/{rec_id}/").status_code, 403
        )
        self.assertEqual(
            client.get(f"/o/{org_slug}/recommendations/{rec_id}/edit/").status_code, 403
        )
        self.assertEqual(
            client.post(
                f"/o/{org_slug}/recommendations/{rec_id}/edit/", {"title": "Denied"}
            ).status_code,
            403,
        )
        self.assertEqual(
            client.post(
                f"/o/{org_slug}/recommendations/{rec_id}/transition/",
                {"target_status": "REVIEW"},
            ).status_code,
            403,
        )
        self.assertEqual(
            client.get(f"/o/{org_slug}/recommendations/{rec_id}/history/").status_code, 403
        )

    def test_h2_tenant_specific_role_isolation_across_all_workspace_views(self):
        client_a, _ = self._login_web(
            "alpha-advisory", "arjun.mehta@alpha.in", "AnalystAPassword!123"
        )
        client_b, _ = self._login_web(
            "alpha-advisory", "priya.nair@alpha.in", "AnalystBPassword!123"
        )
        client_admin, _ = self._login_web(
            "alpha-advisory", "admin@alpha.in", "AlphaAdminPassword!123"
        )
        client_beta_analyst, _ = self._login_web(
            "beta-capital", "beta.analyst@beta.in", "BetaAnalystPassword!123"
        )

        alpha_rec = self._create_draft_via_web(client_a, "alpha-advisory", "H2 Alpha Strategy")
        beta_rec = self._create_draft_via_web(client_beta_analyst, "beta-capital", "H2 Beta Strategy")

        # 1. RESEARCH_ANALYST in Alpha + ORG_MEMBER in Beta
        add_or_update_member(
            organization=self.org_beta,
            user=self.analyst_a,
            role_name=Role.RoleName.ORG_MEMBER,
            is_active=True,
        )
        self.assertEqual(client_a.get("/o/alpha-advisory/workspace/").status_code, 200)
        self.assertEqual(
            client_a.get("/o/alpha-advisory/recommendations/create/").status_code, 200
        )
        self._assert_all_workspace_endpoints_forbidden(client_a, "beta-capital", beta_rec.id)

        # 2. RESEARCH_ANALYST in Alpha + SUPPORT in Beta
        add_or_update_member(
            organization=self.org_beta,
            user=self.analyst_b,
            role_name=Role.RoleName.SUPPORT,
            is_active=True,
        )
        self.assertEqual(client_b.get("/o/alpha-advisory/workspace/").status_code, 200)
        self._assert_all_workspace_endpoints_forbidden(client_b, "beta-capital", beta_rec.id)

        # 3. A new scoped Alpha admin cannot be attached to another tenant.
        from common.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            add_or_update_member(
                organization=self.org_beta, user=self.alpha_admin,
                role_name=Role.RoleName.ORG_MEMBER, is_active=True,
            )
        beta_member = User.objects.create_user(
            email=self.alpha_admin.email, password="OtherTenant!Password123",
            first_name="Separate", is_verified=True, account_organization_id=self.org_beta.pk,
        )
        add_or_update_member(organization=self.org_beta, user=beta_member,
                             role_name=Role.RoleName.ORG_MEMBER, is_active=True)
        self.assertEqual(client_admin.get("/o/alpha-advisory/dashboard/").status_code, 200)
        self.assertEqual(
            client_admin.get("/o/alpha-advisory/recommendations/?status=REVIEW").status_code,
            200,
        )
        self._assert_all_workspace_endpoints_forbidden(client_admin, "beta-capital", beta_rec.id)
        for beta_admin_path in (
            "/o/beta-capital/profile/",
            "/o/beta-capital/members/",
            "/o/beta-capital/users/",
            "/o/beta-capital/brokers/",
            "/o/beta-capital/instruments/",
            "/o/beta-capital/subscriptions/",
            "/o/beta-capital/research/",
            "/o/beta-capital/audit/",
            "/o/beta-capital/settings/",
        ):
            self.assertEqual(client_admin.get(beta_admin_path).status_code, 403)

        # 4. Non-researcher (ORG_MEMBER / SUPPORT) with globally granted recommendation permissions
        rec_perms = Permission.objects.filter(content_type__app_label="recommendations")
        for non_researcher, email, pwd in (
            (self.member_user, "subscriber@alpha.in", "SubscriberPassword!123"),
            (self.support_user, "support@alpha.in", "SupportPassword!123"),
        ):
            assign_role(non_researcher, Role.RoleName.RESEARCH_ANALYST)
            non_researcher.user_permissions.add(*rec_perms)
            c_non, _ = self._login_web("alpha-advisory", email, pwd)
            self._assert_all_workspace_endpoints_forbidden(
                c_non, "alpha-advisory", alpha_rec.id
            )

        # 5. Cross-org 404 remains intact even for valid RESEARCH_ANALYST
        self.assertEqual(
            client_a.get(f"/o/alpha-advisory/recommendations/{beta_rec.id}/").status_code,
            404,
        )
        self.assertEqual(
            client_beta_analyst.get(
                f"/o/beta-capital/recommendations/{alpha_rec.id}/"
            ).status_code,
            404,
        )

    def test_m1_l3_login_redirect_encoding_and_traversal_hardening(self):
        anon = Client()
        # Full path + query string is URL-encoded in ?next=...
        redirect_res = anon.get("/o/alpha-advisory/recommendations/?status=REVIEW&q=NIFTY")
        self.assertEqual(redirect_res.status_code, 302)
        self.assertEqual(
            redirect_res.url,
            "/o/alpha-advisory/login/?next=%2Fo%2Falpha-advisory%2Frecommendations%2F%3Fstatus%3DREVIEW%26q%3DNIFTY",
        )

        # Valid next with query params succeeds on login
        _, post_valid = self._login_web(
            "alpha-advisory",
            "arjun.mehta@alpha.in",
            "AnalystAPassword!123",
            next_url="/o/alpha-advisory/recommendations/?status=REVIEW&q=NIFTY",
        )
        self.assertEqual(post_valid.status_code, 302)
        self.assertEqual(
            post_valid.url,
            "/o/alpha-advisory/recommendations/?status=REVIEW&q=NIFTY",
        )

        # Unsafe / traversal / cross-org redirects are rejected on both GET and POST
        unsafe_targets = [
            "//evil.com",
            "/\\evil.com",
            "/o/beta-capital/workspace/",
            "/o/alpha-advisory/../beta-capital/workspace/",
            "/o/alpha-advisory/%2e%2e/beta-capital/workspace/",
            "/o/alpha-advisory/..%2fbeta-capital/workspace/",
            "/o/alpha-advisory/%252e%252e/beta-capital/workspace/",
            "https://evil.com/o/alpha-advisory/workspace/",
        ]
        for unsafe_next in unsafe_targets:
            get_login = anon.get("/o/alpha-advisory/login/", {"next": unsafe_next})
            self.assertEqual(get_login.status_code, 200)
            self.assertNotContains(get_login, f'value="{unsafe_next}"')

            _, post_login = self._login_web(
                "alpha-advisory",
                "arjun.mehta@alpha.in",
                "AnalystAPassword!123",
                next_url=unsafe_next,
            )
            self.assertEqual(post_login.status_code, 302)
            self.assertEqual(post_login.url, "/o/alpha-advisory/dashboard/")

        # Admin and Super Admin default login redirects remain /dashboard/
        _, admin_login = self._login_web(
            "alpha-advisory", "admin@alpha.in", "AlphaAdminPassword!123"
        )
        self.assertEqual(admin_login.status_code, 302)
        self.assertEqual(admin_login.url, "/o/alpha-advisory/dashboard/")

        _, super_login = self._login_web(
            "alpha-advisory", "root@wiseinvestor.in", "RootPassword!123"
        )
        self.assertEqual(super_login.status_code, 302)
        self.assertEqual(super_login.url, "/o/alpha-advisory/dashboard/")

    def test_m2_formset_bounds_integer_overflow_and_add_leg_hardening(self):
        SystemSetting.objects.update_or_create(
            organization=self.org_alpha,
            setting_key="max_recommendation_legs",
            defaults={"setting_value": {"value": 2}},
        )
        client_a, _ = self._login_web(
            "alpha-advisory", "arjun.mehta@alpha.in", "AnalystAPassword!123"
        )

        # 1. Direct formset check: forged TOTAL_FORMS=1000 is bounded to absolute_max (max_legs + 10)
        bounded_fs = RecommendationLegFormSet(
            {
                "legs-TOTAL_FORMS": "1000",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "1000",
            },
            organization=self.org_alpha,
            prefix="legs",
        )
        self.assertLessEqual(len(bounded_fs.forms), 12)
        self.assertFalse(bounded_fs.is_valid())

        # 2. Forged TOTAL_FORMS=1000 on create POST is rejected cleanly (BR-002)
        forged_total = client_a.post(
            "/o/alpha-advisory/recommendations/create/",
            {
                "title": "M2 Forged Total Forms",
                "underlying_symbol": "NIFTY",
                "exchange": str(self.nfo.id),
                "strategy_type": "BULLISH",
                "category": "OPTIONS",
                "risk_level": "MEDIUM",
                "validity": "INTRADAY",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "submit_action": "draft",
                "legs-TOTAL_FORMS": "1000",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "1000",
                "legs-0-leg_number": "1",
                "legs-0-instrument": str(self.nifty_ce_buy.id),
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "NRML",
                "legs-0-quantity_type": "LOTS",
                "legs-0-recommended_quantity": "1",
            },
        )
        self.assertEqual(forged_total.status_code, 200)
        self.assertContains(forged_total, "cannot exceed 2 legs")
        self.assertFalse(Recommendation.objects.filter(title="M2 Forged Total Forms").exists())

        # 3. Negative TOTAL_FORMS=-5 rejected cleanly
        negative_total = client_a.post(
            "/o/alpha-advisory/recommendations/create/",
            {
                "title": "M2 Negative Total Forms",
                "underlying_symbol": "RELIANCE",
                "exchange": str(self.nse.id),
                "strategy_type": "BULLISH",
                "category": "EQUITY",
                "risk_level": "LOW",
                "validity": "INTRADAY",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "submit_action": "draft",
                "legs-TOTAL_FORMS": "-5",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "1000",
            },
        )
        self.assertEqual(negative_total.status_code, 200)
        self.assertFalse(
            Recommendation.objects.filter(title="M2 Negative Total Forms").exists()
        )

        # 4. Integer overflow rejected by form validation without DB crash
        overflow_res = client_a.post(
            "/o/alpha-advisory/recommendations/create/",
            {
                "title": "M2 Integer Overflow",
                "underlying_symbol": "RELIANCE",
                "exchange": str(self.nse.id),
                "strategy_type": "BULLISH",
                "category": "EQUITY",
                "risk_level": "LOW",
                "validity": "INTRADAY",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "submit_action": "draft",
                "legs-TOTAL_FORMS": "1",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "1000",
                "legs-0-leg_number": "9999999999",
                "legs-0-instrument": str(self.reliance_eq.id),
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "CNC",
                "legs-0-quantity_type": "UNITS",
                "legs-0-recommended_quantity": "2147483648",
            },
        )
        self.assertEqual(overflow_res.status_code, 200)
        self.assertContains(overflow_res, "2147483647")
        self.assertFalse(Recommendation.objects.filter(title="M2 Integer Overflow").exists())

        # 5. add_leg normalizes negative and malformed TOTAL_FORMS, caps active legs, and supports DELETE+add replacement
        for bad_total in ("-5", "abc"):
            norm_res = client_a.post(
                "/o/alpha-advisory/recommendations/create/",
                {
                    "add_leg": "1",
                    "legs-TOTAL_FORMS": bad_total,
                    "legs-INITIAL_FORMS": "0",
                },
            )
            self.assertEqual(norm_res.status_code, 200)
            self.assertContains(norm_res, 'name="legs-TOTAL_FORMS" value="1"')

        cap_res = client_a.post(
            "/o/alpha-advisory/recommendations/create/",
            {
                "add_leg": "1",
                "legs-TOTAL_FORMS": "2",
                "legs-INITIAL_FORMS": "0",
            },
        )
        self.assertEqual(cap_res.status_code, 200)
        self.assertContains(cap_res, "Maximum 2 legs allowed.")
        self.assertContains(cap_res, 'name="legs-TOTAL_FORMS" value="2"')

        replace_add_res = client_a.post(
            "/o/alpha-advisory/recommendations/create/",
            {
                "add_leg": "1",
                "legs-TOTAL_FORMS": "2",
                "legs-INITIAL_FORMS": "0",
                "legs-0-leg_number": "1",
                "legs-0-instrument": str(self.nifty_ce_buy.id),
                "legs-1-leg_number": "2",
                "legs-1-DELETE": "on",
            },
        )
        self.assertEqual(replace_add_res.status_code, 200)
        self.assertContains(replace_add_res, 'name="legs-TOTAL_FORMS" value="3"')

        replace_submit = client_a.post(
            "/o/alpha-advisory/recommendations/create/",
            {
                "title": "M2 Replaced Leg Strategy",
                "underlying_symbol": "NIFTY",
                "exchange": str(self.nfo.id),
                "strategy_type": "BULLISH",
                "category": "OPTIONS",
                "risk_level": "LOW",
                "validity": "POSITIONAL",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "submit_action": "draft",
                "legs-TOTAL_FORMS": "3",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "1000",
                "legs-0-leg_number": "1",
                "legs-0-instrument": str(self.nifty_ce_buy.id),
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "NRML",
                "legs-0-quantity_type": "LOTS",
                "legs-0-recommended_quantity": "1",
                "legs-1-leg_number": "2",
                "legs-1-instrument": "",
                "legs-1-DELETE": "on",
                "legs-2-leg_number": "2",
                "legs-2-instrument": str(self.nifty_ce_sell.id),
                "legs-2-transaction_type": "SELL",
                "legs-2-product_type": "NRML",
                "legs-2-quantity_type": "LOTS",
                "legs-2-recommended_quantity": "1",
            },
        )
        self.assertEqual(replace_submit.status_code, 302)
        replaced_rec = Recommendation.objects.get(title="M2 Replaced Leg Strategy")
        self.assertEqual(replaced_rec.legs.count(), 2)

    def test_l4_authoring_form_includes_double_submit_safeguard(self):
        client_a, _ = self._login_web(
            "alpha-advisory", "arjun.mehta@alpha.in", "AnalystAPassword!123"
        )
        create_res = client_a.get("/o/alpha-advisory/recommendations/create/")
        self.assertEqual(create_res.status_code, 200)
        self.assertContains(create_res, 'id="wi-rec-authoring-form"')
        self.assertContains(create_res, "data-submit-action-proxy")
        self.assertContains(create_res, "Saving...")
        self.assertContains(create_res, "pageshow")

        rec = self._create_draft_via_web(client_a, "alpha-advisory", "L4 Draft Strategy")
        edit_res = client_a.get(f"/o/alpha-advisory/recommendations/{rec.id}/edit/")
        self.assertEqual(edit_res.status_code, 200)
        self.assertContains(edit_res, 'id="wi-rec-authoring-form"')
        self.assertContains(edit_res, "data-submit-action-proxy")

    def test_organization_interfaces_expose_individual_researcher_urls_and_preserve_isolation(self):
        # Add an unverified analyst in Alpha to ensure unverified analysts are excluded
        unverified_analyst = User.objects.create_user(
            email="unverified.analyst@alpha.in",
            password="UnverifiedPassword!123",
            first_name="Unverified",
            last_name="Analyst",
            is_verified=False,
            is_active=True,
        )
        unverified_mem, _ = add_or_update_member(
            organization=self.org_alpha,
            user=unverified_analyst,
            role_name=Role.RoleName.RESEARCH_ANALYST,
            invited_by=self.alpha_admin,
            is_active=True,
        )
        # Ensure user remains unverified to test unverified exclusion
        unverified_analyst.is_verified = False
        unverified_analyst.save(update_fields=["is_verified"])

        a_slug = get_analyst_public_identifier(self.analyst_a_mem)
        b_slug = get_analyst_public_identifier(self.analyst_b_mem)
        inactive_slug = get_analyst_public_identifier(self.inactive_mem)
        unverified_slug = get_analyst_public_identifier(unverified_mem)
        beta_slug = get_analyst_public_identifier(self.beta_analyst_mem)

        a_path = f"/o/alpha-advisory/analysts/{a_slug}/"
        b_path = f"/o/alpha-advisory/analysts/{b_slug}/"
        inactive_path = f"/o/alpha-advisory/analysts/{inactive_slug}/"
        unverified_path = f"/o/alpha-advisory/analysts/{unverified_slug}/"
        beta_path = f"/o/beta-capital/analysts/{beta_slug}/"

        # 1. Super Admin Organization Detail & Members pages
        sa_client = Client()
        sa_login = sa_client.post(
            "/superadmin/login/",
            {"email": "root@wiseinvestor.in", "password": "RootPassword!123"},
        )
        self.assertEqual(sa_login.status_code, 302)

        sa_detail = sa_client.get(f"/superadmin/organizations/{self.org_alpha.id}/")
        self.assertEqual(sa_detail.status_code, 200)
        self.assertContains(sa_detail, "/o/alpha-advisory/")
        self.assertContains(sa_detail, "Research Analysts (2)")
        self.assertContains(sa_detail, "Arjun Mehta")
        self.assertContains(sa_detail, "Priya Nair")
        self.assertContains(sa_detail, a_path)
        self.assertContains(sa_detail, b_path)
        self.assertContains(sa_detail, "Copy URL")
        self.assertContains(sa_detail, "Open Profile")
        self.assertNotContains(sa_detail, inactive_path)
        self.assertNotContains(sa_detail, unverified_path)
        self.assertNotContains(sa_detail, beta_path)

        sa_members = sa_client.get(f"/superadmin/organizations/{self.org_alpha.id}/members/")
        self.assertEqual(sa_members.status_code, 200)
        self.assertContains(sa_members, a_path)
        self.assertContains(sa_members, b_path)
        self.assertContains(sa_members, "Copy URL")
        self.assertContains(sa_members, "Open Profile")
        self.assertNotContains(sa_members, inactive_path)
        self.assertNotContains(sa_members, unverified_path)

        # 2. Django Admin Organization Detail/Change page
        sa_client.force_login(self.super_admin)
        dj_detail = sa_client.get(
            f"/django-admin/organizations/organization/{self.org_alpha.id}/change/"
        )
        self.assertEqual(dj_detail.status_code, 200)
        self.assertContains(dj_detail, "Research Analysts")
        self.assertContains(dj_detail, "/o/alpha-advisory/")
        self.assertContains(dj_detail, "Arjun Mehta")
        self.assertContains(dj_detail, "Priya Nair")
        self.assertContains(dj_detail, a_path)
        self.assertContains(dj_detail, b_path)
        self.assertContains(dj_detail, "Copy URL")
        self.assertContains(dj_detail, "Open Profile")
        self.assertNotContains(dj_detail, inactive_path)
        self.assertNotContains(dj_detail, unverified_path)
        self.assertNotContains(dj_detail, beta_path)

        # Alpha Org Admin in Django Admin sees Alpha's analysts but cannot open Beta
        alpha_dj_client = Client()
        alpha_dj_client.force_login(self.alpha_admin)
        alpha_dj_detail = alpha_dj_client.get(
            f"/django-admin/organizations/organization/{self.org_alpha.id}/change/"
        )
        self.assertEqual(alpha_dj_detail.status_code, 200)
        self.assertContains(alpha_dj_detail, a_path)
        self.assertNotContains(alpha_dj_detail, beta_path)
        beta_dj_from_alpha = alpha_dj_client.get(
            f"/django-admin/organizations/organization/{self.org_beta.id}/change/"
        )
        self.assertIn(beta_dj_from_alpha.status_code, (302, 403, 404))

        # 3. Organization Portal Management Interface (Dashboard & Members)
        org_client, _ = self._login_web(
            "alpha-advisory", "admin@alpha.in", "AlphaAdminPassword!123"
        )
        org_dash = org_client.get("/o/alpha-advisory/dashboard/")
        self.assertEqual(org_dash.status_code, 200)
        self.assertContains(org_dash, "/o/alpha-advisory/")
        self.assertContains(org_dash, "Organisation Workspace")
        self.assertContains(org_dash, a_path)
        self.assertContains(org_dash, b_path)
        self.assertContains(org_dash, "Copy Profile URL")
        self.assertContains(org_dash, "Open Profile")
        self.assertNotContains(org_dash, inactive_path)
        self.assertNotContains(org_dash, unverified_path)
        self.assertNotContains(org_dash, beta_path)

        org_members = org_client.get("/o/alpha-advisory/members/")
        self.assertEqual(org_members.status_code, 200)
        self.assertContains(org_members, a_path)
        self.assertContains(org_members, b_path)
        self.assertNotContains(org_members, inactive_path)
        self.assertNotContains(org_members, unverified_path)

        org_member_detail = org_client.get(
            f"/o/alpha-advisory/members/{self.analyst_a_mem.id}/"
        )
        self.assertEqual(org_member_detail.status_code, 200)
        self.assertContains(org_member_detail, "Public Researcher Profile")
        self.assertContains(org_member_detail, a_path)
        self.assertContains(org_member_detail, "Copy URL")
        self.assertContains(org_member_detail, "Open Profile")
        self.assertNotContains(org_member_detail, "Member Management URL")
        self.assertNotContains(org_member_detail, 'id="member-management-url"')
        self.assertNotContains(org_member_detail, "Public Analyst Profile")

        # Tenant isolation: Beta admin cannot open Alpha's management portal
        beta_client, _ = self._login_web(
            "beta-capital", "admin@beta.in", "BetaAdminPassword!123"
        )
        self.assertEqual(beta_client.get("/o/alpha-advisory/dashboard/").status_code, 403)
        self.assertEqual(beta_client.get("/o/alpha-advisory/members/").status_code, 403)

    def test_listed_researcher_profile_url_and_enter_workspace_login_flow(self):
        # Give each analyst their own private draft to verify workspace isolation
        client_a_seed, _ = self._login_web(
            "alpha-advisory", "arjun.mehta@alpha.in", "AnalystAPassword!123"
        )
        self._create_draft_via_web(client_a_seed, "alpha-advisory", "Arjun Private Draft")

        client_b_seed, _ = self._login_web(
            "alpha-advisory", "priya.nair@alpha.in", "AnalystBPassword!123"
        )
        self._create_draft_via_web(client_b_seed, "alpha-advisory", "Priya Private Draft")

        a_path = f"/o/alpha-advisory/analysts/{get_analyst_public_identifier(self.analyst_a_mem)}/"
        b_path = f"/o/alpha-advisory/analysts/{get_analyst_public_identifier(self.analyst_b_mem)}/"
        anon = Client()

        for path, expected_name in (
            (a_path, "Arjun Mehta"),
            (b_path, "Priya Nair"),
        ):
            profile_res = anon.get(path)
            self.assertEqual(profile_res.status_code, 200)
            self.assertContains(profile_res, expected_name)
            self.assertContains(profile_res, "Enter Workspace")
            self.assertContains(
                profile_res,
                "/o/alpha-advisory/login/?next=/o/alpha-advisory/dashboard/",
            )
            self.assertNotContains(profile_res, "Arjun Private Draft")
            self.assertNotContains(profile_res, "Priya Private Draft")
            self.assertNotContains(profile_res, "arjun.mehta@alpha.in")
            self.assertNotContains(profile_res, "priya.nair@alpha.in")

        # Unauthenticated direct workspace access redirects through org login
        unauth_ws = anon.get("/o/alpha-advisory/workspace/")
        self.assertEqual(unauth_ws.status_code, 302)
        self.assertEqual(
            unauth_ws.url,
            "/o/alpha-advisory/login/?next=%2Fo%2Falpha-advisory%2Fworkspace%2F",
        )

        # Unauthenticated visitor clicking Enter Workspace reaches org login form
        login_page = anon.get("/o/alpha-advisory/login/?next=/o/alpha-advisory/workspace/")
        self.assertEqual(login_page.status_code, 200)
        self.assertContains(login_page, 'name="next" value="/o/alpha-advisory/workspace/"')

        # Authenticating via org login lands each researcher in their OWN workspace
        a_client, a_login = self._login_web(
            "alpha-advisory",
            "arjun.mehta@alpha.in",
            "AnalystAPassword!123",
            next_url="/o/alpha-advisory/workspace/",
        )
        self.assertEqual(a_login.status_code, 302)
        self.assertEqual(a_login.url, "/o/alpha-advisory/workspace/")
        a_ws = a_client.get("/o/alpha-advisory/workspace/")
        self.assertEqual(a_ws.status_code, 200)
        self.assertContains(a_ws, "Arjun Private Draft")
        self.assertNotContains(a_ws, "Priya Private Draft")

        b_client, b_login = self._login_web(
            "alpha-advisory",
            "priya.nair@alpha.in",
            "AnalystBPassword!123",
            next_url="/o/alpha-advisory/workspace/",
        )
        self.assertEqual(b_login.status_code, 302)
        self.assertEqual(b_login.url, "/o/alpha-advisory/workspace/")
        b_ws = b_client.get("/o/alpha-advisory/workspace/")
        self.assertEqual(b_ws.status_code, 200)
        self.assertContains(b_ws, "Priya Private Draft")
        self.assertNotContains(b_ws, "Arjun Private Draft")

        # Cross-tenant login attempt from Beta analyst into Alpha is rejected
        _, cross_login = self._login_web(
            "alpha-advisory",
            "beta.analyst@beta.in",
            "BetaAnalystPassword!123",
            next_url="/o/alpha-advisory/workspace/",
        )
        self.assertEqual(cross_login.status_code, 200)
        self.assertContains(cross_login, "Invalid email or password.")

    def test_create_draft_and_submit_for_review_redirect_to_workspace_and_appear_correctly(self):
        client_a, _ = self._login_web(
            "alpha-advisory", "arjun.mehta@alpha.in", "AnalystAPassword!123"
        )
        client_b, _ = self._login_web(
            "alpha-advisory", "priya.nair@alpha.in", "AnalystBPassword!123"
        )
        client_admin, _ = self._login_web(
            "alpha-advisory", "admin@alpha.in", "AlphaAdminPassword!123"
        )
        client_beta, _ = self._login_web(
            "beta-capital", "beta.analyst@beta.in", "BetaAnalystPassword!123"
        )

        # 1. Save as Draft redirects directly to researcher's My Workspace and is visible with DRAFT status
        draft_res = client_a.post(
            "/o/alpha-advisory/recommendations/create/",
            {
                "title": "Workspace Draft Verification",
                "description": "Draft strategy saved from workspace.",
                "strategy_type": "BULLISH",
                "category": "EQUITY",
                "underlying_symbol": "RELIANCE",
                "exchange": str(self.nse.id),
                "target_value": "3100.12",
                "stop_loss_value": "2840.05",
                "risk_level": "MEDIUM",
                "estimated_capital": "50000.00",
                "capital_source": "Cash",
                "validity": "SWING",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "submit_action": "draft",
                "legs-TOTAL_FORMS": "1",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "10",
                "legs-0-leg_number": "1",
                "legs-0-instrument": str(self.reliance_eq.id),
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "CNC",
                "legs-0-quantity_type": "UNITS",
                "legs-0-recommended_quantity": "10",
                "legs-0-entry_price_min": "2895.12",
                "legs-0-entry_price_max": "2910.45",
                "legs-0-target_price": "3100.12",
                "legs-0-stop_loss_price": "2840.05",
            },
        )
        self.assertEqual(draft_res.status_code, 302)
        self.assertEqual(draft_res.url, "/o/alpha-advisory/workspace/")

        draft_rec = Recommendation.objects.get(title="Workspace Draft Verification")
        self.assertEqual(draft_rec.created_by, self.analyst_a)
        self.assertEqual(draft_rec.organization, self.org_alpha)
        self.assertEqual(draft_rec.status, Recommendation.Status.DRAFT)

        ws_after_draft = client_a.get("/o/alpha-advisory/workspace/")
        self.assertEqual(ws_after_draft.status_code, 200)
        self.assertContains(ws_after_draft, draft_rec.recommendation_code)
        self.assertContains(ws_after_draft, "Workspace Draft Verification")
        self.assertContains(ws_after_draft, "DRAFT")
        self.assertContains(
            ws_after_draft,
            f"/o/alpha-advisory/recommendations/{draft_rec.id}/edit/",
        )

        # 2. Save & Submit for Review redirects to My Workspace, saves with REVIEW status,
        #    cannot be edited directly until withdrawn, and is visible in Org Admin review queue
        review_res = client_a.post(
            "/o/alpha-advisory/recommendations/create/",
            {
                "title": "Workspace Direct Review Submission",
                "description": "Ready for Org Admin review.",
                "strategy_type": "BULLISH",
                "category": "OPTIONS",
                "underlying_symbol": "NIFTY",
                "exchange": str(self.nfo.id),
                "expiry_date": "2026-11-26",
                "target_value": "220.50",
                "stop_loss_value": "95.25",
                "risk_level": "LOW",
                "validity": "POSITIONAL",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "submit_action": "review",
                "legs-TOTAL_FORMS": "1",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "10",
                "legs-0-leg_number": "1",
                "legs-0-instrument": str(self.nifty_ce_buy.id),
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "NRML",
                "legs-0-quantity_type": "LOTS",
                "legs-0-recommended_quantity": "2",
                "legs-0-entry_price_min": "140.10",
                "legs-0-entry_price_max": "145.35",
            },
        )
        self.assertEqual(review_res.status_code, 302)
        self.assertEqual(review_res.url, "/o/alpha-advisory/workspace/")

        review_rec = Recommendation.objects.get(title="Workspace Direct Review Submission")
        self.assertEqual(review_rec.created_by, self.analyst_a)
        self.assertEqual(review_rec.organization, self.org_alpha)
        self.assertEqual(review_rec.status, Recommendation.Status.REVIEW)
        self.assertEqual(review_rec.version, 2)

        ws_after_review = client_a.get("/o/alpha-advisory/workspace/")
        self.assertEqual(ws_after_review.status_code, 200)
        self.assertContains(ws_after_review, review_rec.recommendation_code)
        self.assertContains(ws_after_review, "Workspace Direct Review Submission")
        self.assertContains(ws_after_review, "REVIEW")
        self.assertContains(
            ws_after_review,
            f"/o/alpha-advisory/recommendations/{review_rec.id}/",
        )
        self.assertNotContains(
            ws_after_review,
            f"/o/alpha-advisory/recommendations/{review_rec.id}/edit/",
        )

        # Researcher can view detail (including Withdraw to Draft), cannot edit directly
        detail_res = client_a.get(f"/o/alpha-advisory/recommendations/{review_rec.id}/")
        self.assertEqual(detail_res.status_code, 200)
        self.assertContains(detail_res, "Withdraw to Draft")
        self.assertEqual(
            client_a.get(f"/o/alpha-advisory/recommendations/{review_rec.id}/edit/").status_code,
            302,
        )

        # Org Admin sees it in review queue
        admin_queue = client_admin.get("/o/alpha-advisory/recommendations/?status=REVIEW")
        self.assertEqual(admin_queue.status_code, 200)
        self.assertContains(admin_queue, review_rec.recommendation_code)

        # Other researchers in same org and other orgs never see it
        self.assertNotContains(
            client_b.get("/o/alpha-advisory/workspace/"),
            review_rec.recommendation_code,
        )
        self.assertEqual(
            client_b.get(f"/o/alpha-advisory/recommendations/{review_rec.id}/").status_code,
            403,
        )
        self.assertNotContains(
            client_beta.get("/o/beta-capital/workspace/"),
            review_rec.recommendation_code,
        )
        self.assertEqual(
            client_beta.get(f"/o/beta-capital/recommendations/{review_rec.id}/").status_code,
            404,
        )

    def test_validation_errors_surface_alert_and_empty_instrument_warning(self):
        client_a, _ = self._login_web(
            "alpha-advisory", "arjun.mehta@alpha.in", "AnalystAPassword!123"
        )

        # Validation error on a leg field (negative target_price) surfaces top-level alert AND field error
        err_res = client_a.post(
            "/o/alpha-advisory/recommendations/create/",
            {
                "title": "Negative Target Test",
                "underlying_symbol": "RELIANCE",
                "exchange": str(self.nse.id),
                "strategy_type": "BULLISH",
                "category": "EQUITY",
                "risk_level": "MEDIUM",
                "validity": "INTRADAY",
                "recommendation_type": "LIVE",
                "visibility": "FREE",
                "submit_action": "review",
                "legs-TOTAL_FORMS": "1",
                "legs-INITIAL_FORMS": "0",
                "legs-MIN_NUM_FORMS": "1",
                "legs-MAX_NUM_FORMS": "10",
                "legs-0-leg_number": "1",
                "legs-0-instrument": str(self.reliance_eq.id),
                "legs-0-transaction_type": "BUY",
                "legs-0-product_type": "CNC",
                "legs-0-quantity_type": "UNITS",
                "legs-0-recommended_quantity": "5",
                "legs-0-target_price": "-10",
            },
        )
        self.assertEqual(err_res.status_code, 200)
        self.assertContains(err_res, "Could not save recommendation:")
        self.assertContains(err_res, "Price cannot be negative.")
        self.assertFalse(Recommendation.objects.filter(title="Negative Target Test").exists())

        # Empty instrument catalog renders helpful warning & global instruments show in org list
        inst_list_res = client_a.get("/o/alpha-advisory/instruments/")
        self.assertEqual(inst_list_res.status_code, 200)
        self.assertContains(inst_list_res, "RELIANCE")

        Instrument.objects.all().delete()
        empty_form_res = client_a.get("/o/alpha-advisory/recommendations/create/")
        self.assertEqual(empty_form_res.status_code, 200)
        self.assertContains(empty_form_res, "No active instruments are configured yet.")
        self.assertContains(empty_form_res, 'removeAttribute("required")')

        from django.core.management import call_command

        call_command("seed_default_instruments")
        seeded_count = Instrument.objects.count()
        self.assertGreater(seeded_count, 0)
        call_command("seed_default_instruments")
        self.assertEqual(Instrument.objects.count(), seeded_count)

    def test_researcher_navigation_profile_urls_and_workspace_auth_complete(self):
        """End-to-end verification of Open Profile, Enter Workspace, duplicate URL consolidation, and RBAC."""
        import re

        # Seed private drafts for Analyst A, Analyst B, and Beta Analyst
        seed_a, _ = self._login_web(
            "alpha-advisory", "arjun.mehta@alpha.in", "AnalystAPassword!123"
        )
        rec_a = self._create_draft_via_web(seed_a, "alpha-advisory", "Arjun Nav Draft")
        rec_a_review = self._create_draft_via_web(
            seed_a, "alpha-advisory", "Arjun Nav Review"
        )
        rec_a_review.status = Recommendation.Status.REVIEW
        rec_a_review.save(update_fields=["status"])

        seed_b, _ = self._login_web(
            "alpha-advisory", "priya.nair@alpha.in", "AnalystBPassword!123"
        )
        rec_b = self._create_draft_via_web(seed_b, "alpha-advisory", "Priya Nav Draft")

        seed_beta, _ = self._login_web(
            "beta-capital", "beta.analyst@beta.in", "BetaAnalystPassword!123"
        )
        rec_beta = self._create_draft_via_web(seed_beta, "beta-capital", "Beta Nav Draft")

        a_slug = get_analyst_public_identifier(self.analyst_a_mem)
        b_slug = get_analyst_public_identifier(self.analyst_b_mem)
        beta_slug = get_analyst_public_identifier(self.beta_analyst_mem)

        a_public_path = f"/o/alpha-advisory/analysts/{a_slug}/"
        b_public_path = f"/o/alpha-advisory/analysts/{b_slug}/"
        beta_public_path = f"/o/beta-capital/analysts/{beta_slug}/"
        a_member_path = f"/o/alpha-advisory/members/{self.analyst_a_mem.id}/"
        ws_path = "/o/alpha-advisory/workspace/"
        dashboard_path = "/o/alpha-advisory/dashboard/"
        expected_login_ws = "/o/alpha-advisory/login/?next=%2Fo%2Falpha-advisory%2Fworkspace%2F"
        expected_login_dashboard = "/o/alpha-advisory/login/?next=%2Fo%2Falpha-advisory%2Fdashboard%2F"

        # ------------------------------------------------------------------
        # 1, 2, 3, 10: Admin UI Open Profile & Copy URLs point to canonical public profile
        # and work with zero session/cookies (Incognito behavior).
        # ------------------------------------------------------------------
        admin_client, _ = self._login_web(
            "alpha-advisory", "admin@alpha.in", "AlphaAdminPassword!123"
        )
        dash_html = admin_client.get("/o/alpha-advisory/dashboard/").content.decode("utf-8")
        # Open Profile button for Analyst A & B points to public profile, NOT /members/
        self.assertRegex(
            dash_html,
            rf'<a[^>]*href="{re.escape(a_public_path)}"[^>]*>\s*Open Profile\s*</a>',
        )
        self.assertRegex(
            dash_html,
            rf'<a[^>]*href="{re.escape(b_public_path)}"[^>]*>\s*Open Profile\s*</a>',
        )
        self.assertRegex(
            dash_html,
            rf'data-copy-text="https?://[^"]*{re.escape(a_public_path)}"[^>]*>\s*Copy Profile URL\s*</button>',
        )
        # Non-researcher (e.g., Support) uses Member Details, NOT Open Profile pointing to /members/
        self.assertNotRegex(
            dash_html,
            rf'href="/o/alpha-advisory/members/\d+/"[^>]*>\s*Open Profile\s*</a>',
        )
        self.assertNotRegex(
            dash_html,
            rf'data-copy-text="https?://[^"]*/o/alpha-advisory/members/\d+/"',
        )

        # Member Detail consolidates duplicate links into one "Public Researcher Profile"
        member_detail_html = admin_client.get(a_member_path).content.decode("utf-8")
        self.assertIn("Public Researcher Profile", member_detail_html)
        self.assertNotIn("Member Management URL", member_detail_html)
        self.assertNotIn('id="member-management-url"', member_detail_html)
        self.assertNotIn("Public Analyst Profile", member_detail_html)
        self.assertNotIn("Back to Workspace", member_detail_html)
        self.assertRegex(
            member_detail_html,
            rf'<input[^>]*id="public-researcher-profile-url"[^>]*value="https?://[^"]*{re.escape(a_public_path)}"',
        )
        self.assertRegex(
            member_detail_html,
            rf'<a[^>]*href="{re.escape(a_public_path)}"[^>]*>\s*Open Profile\s*</a>',
        )

        # Member List & SuperAdmin Member List & SuperAdmin Detail also expose same canonical URL
        members_list_html = admin_client.get("/o/alpha-advisory/members/").content.decode("utf-8")
        self.assertRegex(
            members_list_html,
            rf'<a[^>]*href="{re.escape(a_public_path)}"[^>]*>\s*Open Profile\s*</a>',
        )

        # Anonymous / Incognito visitor opens public profile directly from those hrefs without redirect
        anon = Client()
        for path, expected_name in ((a_public_path, "Arjun Mehta"), (b_public_path, "Priya Nair")):
            res = anon.get(path, follow=False)
            self.assertEqual(res.status_code, 200)
            html = res.content.decode("utf-8")
            self.assertIn(expected_name, html)
            self.assertIn("Public Researcher Profile", html)
            self.assertIn(path, html)

        # ------------------------------------------------------------------
        # 11: Public profile does NOT expose private member-management info
        # ------------------------------------------------------------------
        anon_a_html = anon.get(a_public_path).content.decode("utf-8")
        self.assertNotIn("arjun.mehta@alpha.in", anon_a_html)
        self.assertNotIn("Arjun Nav Draft", anon_a_html)
        self.assertNotIn("Arjun Nav Review", anon_a_html)
        self.assertNotIn("/o/alpha-advisory/members/", anon_a_html)
        self.assertNotIn("Edit Member", anon_a_html)
        self.assertNotIn("Member Details", anon_a_html)
        self.assertNotIn('id="recent-activity"', anon_a_html)

        # ------------------------------------------------------------------
        # 4 & 5: Anonymous visitor clicking Enter Workspace goes to org login with ?next=,
        # and logging in lands in the researcher's own workspace.
        # ------------------------------------------------------------------
        self.assertRegex(
            anon_a_html,
            rf'<a[^>]*href="{re.escape(expected_login_dashboard)}"[^>]*>\s*Enter Workspace\s*</a>',
        )
        login_form_res = anon.get(expected_login_dashboard, follow=False)
        self.assertEqual(login_form_res.status_code, 200)
        self.assertContains(login_form_res, f'name="next" value="{dashboard_path}"')

        # Direct workspace request while anonymous also redirects to org login preserving ?next=
        ws_anon_res = anon.get(ws_path, follow=False)
        self.assertEqual(ws_anon_res.status_code, 302)
        self.assertEqual(ws_anon_res.url, expected_login_ws)

        # Successful researcher login returns to the researcher dashboard.
        a_client, a_login_res = self._login_web(
            "alpha-advisory",
            "arjun.mehta@alpha.in",
            "AnalystAPassword!123",
            next_url=dashboard_path,
        )
        self.assertEqual(a_login_res.status_code, 302)
        self.assertEqual(a_login_res.url, dashboard_path)
        a_dashboard_res = a_client.get(dashboard_path)
        self.assertEqual(a_dashboard_res.status_code, 200)
        self.assertContains(a_dashboard_res, "Researcher Workspace")
        self.assertContains(a_dashboard_res, "+ New Recommendation")
        self.assertContains(a_dashboard_res, "Public Researcher Profile")
        self.assertContains(a_dashboard_res, "Arjun Nav Draft")
        self.assertNotContains(a_dashboard_res, "Priya Nav Draft")
        self.assertContains(a_dashboard_res, a_public_path)

        # The dedicated workspace route remains available and scoped to the logged-in researcher.
        a_ws_res = a_client.get(ws_path)
        self.assertEqual(a_ws_res.status_code, 200)
        self.assertContains(a_ws_res, "Arjun Nav Draft")
        self.assertNotContains(a_ws_res, "Priya Nav Draft")

        # ------------------------------------------------------------------
        # 6 & 7: Already authenticated researcher enters own workspace directly
        # without login redirects, and cannot access another researcher's workspace.
        # ------------------------------------------------------------------
        # Viewing own profile -> Enter Workspace links directly to the org dashboard.
        a_own_prof = a_client.get(a_public_path).content.decode("utf-8")
        self.assertRegex(
            a_own_prof,
            rf'<a[^>]*href="{re.escape(dashboard_path)}"[^>]*>\s*Enter Workspace\s*</a>',
        )
        self.assertNotIn(expected_login_dashboard, a_own_prof)

        # Viewing Researcher B's profile as Researcher A -> Enter Workspace opens A's own workspace
        # directly (no /login/ detour, never exposes B's drafts)
        a_on_b_prof = a_client.get(b_public_path).content.decode("utf-8")
        self.assertRegex(
            a_on_b_prof,
            rf'<a[^>]*href="{re.escape(dashboard_path)}"[^>]*>\s*Enter Workspace\s*</a>',
        )
        self.assertNotIn(expected_login_dashboard, a_on_b_prof)
        self.assertNotContains(a_client.get(ws_path), "Priya Nav Draft")

        # Even if authenticated researcher visits /login/?next=/dashboard/, it redirects there.
        a_login_next_res = a_client.get(expected_login_dashboard, follow=False)
        self.assertEqual(a_login_next_res.status_code, 302)
        self.assertEqual(a_login_next_res.url, dashboard_path)

        # Directory also points authenticated analyst directly to /workspace/
        a_dir_html = a_client.get("/o/alpha-advisory/analysts/").content.decode("utf-8")
        self.assertIn(ws_path, a_dir_html)
        self.assertNotIn(expected_login_ws, a_dir_html)

        # Researcher A cannot access Researcher B's private recommendation
        self.assertEqual(
            a_client.get(f"/o/alpha-advisory/recommendations/{rec_b.id}/").status_code,
            403,
        )
        self.assertEqual(
            a_client.get(f"/o/alpha-advisory/recommendations/{rec_b.id}/edit/").status_code,
            403,
        )

        # ------------------------------------------------------------------
        # 8: Organisation Admin is NOT treated as the researcher
        # ------------------------------------------------------------------
        admin_on_a_prof = admin_client.get(a_public_path).content.decode("utf-8")
        self.assertNotIn("Enter Workspace", admin_on_a_prof)
        self.assertNotIn(a_member_path, admin_on_a_prof)
        self.assertNotIn(
            f"/o/alpha-advisory/members/{self.analyst_a_mem.id}/edit/", admin_on_a_prof
        )
        self.assertNotIn("arjun.mehta@alpha.in", admin_on_a_prof)
        self.assertNotIn("Arjun Nav Draft", admin_on_a_prof)
        self.assertNotIn("Arjun Nav Review", admin_on_a_prof)
        self.assertNotIn('id="recent-activity"', admin_on_a_prof)
        self.assertNotIn("History", admin_on_a_prof)

        # Direct workspace access by Org Admin is forbidden (403)
        self.assertEqual(admin_client.get(ws_path).status_code, 403)
        # /login/?next=/workspace/ while logged in as Org Admin does not grant researcher access.
        admin_login_ws = admin_client.get(expected_login_ws, follow=True)
        self.assertEqual(admin_login_ws.status_code, 403)
        # Recommendations list & detail do not show My Workspace link to Org Admin
        self.assertNotIn(
            ws_path,
            admin_client.get("/o/alpha-advisory/recommendations/").content.decode("utf-8"),
        )
        self.assertNotIn(
            ws_path,
            admin_client.get(f"/o/alpha-advisory/recommendations/{rec_a.id}/").content.decode("utf-8"),
        )

        # ------------------------------------------------------------------
        # 9: Member management remains protected
        # ------------------------------------------------------------------
        anon_mem_res = anon.get(a_member_path, follow=False)
        self.assertEqual(anon_mem_res.status_code, 302)
        self.assertEqual(
            anon_mem_res.url,
            f"/o/alpha-advisory/login/?next=%2Fo%2Falpha-advisory%2Fmembers%2F{self.analyst_a_mem.id}%2F",
        )
        self.assertEqual(a_client.get("/o/alpha-advisory/members/").status_code, 403)
        self.assertEqual(a_client.get(a_member_path).status_code, 403)
        self.assertEqual(
            a_client.get(f"/o/alpha-advisory/members/{self.analyst_a_mem.id}/edit/").status_code,
            403,
        )

        # ------------------------------------------------------------------
        # 12: Cross-organisation access remains blocked
        # ------------------------------------------------------------------
        # Cross-org analyst slug returns 404
        self.assertEqual(anon.get(f"/o/alpha-advisory/analysts/{beta_slug}/").status_code, 404)
        self.assertEqual(anon.get(f"/o/beta-capital/analysts/{a_slug}/").status_code, 404)

        # Authenticated Beta analyst viewing Alpha public profile is NOT treated as Alpha member
        beta_client, _ = self._login_web(
            "beta-capital", "beta.analyst@beta.in", "BetaAnalystPassword!123"
        )
        beta_on_alpha_prof = beta_client.get(a_public_path)
        self.assertEqual(beta_on_alpha_prof.status_code, 200)
        beta_on_alpha_html = beta_on_alpha_prof.content.decode("utf-8")
        self.assertNotIn("/o/alpha-advisory/dashboard/\">Dashboard", beta_on_alpha_html)
        self.assertNotIn("arjun.mehta@alpha.in", beta_on_alpha_html)
        self.assertIn(expected_login_dashboard, beta_on_alpha_html)

        # Beta analyst blocked from Alpha workspace, recommendations, and member detail
        self.assertEqual(beta_client.get(dashboard_path).status_code, 403)
        self.assertEqual(beta_client.get("/o/alpha-advisory/workspace/").status_code, 403)
        self.assertEqual(
            beta_client.get(f"/o/alpha-advisory/recommendations/{rec_a.id}/").status_code,
            403,
        )
        self.assertEqual(beta_client.get(a_member_path).status_code, 403)
        self.assertEqual(
            a_client.get(f"/o/beta-capital/recommendations/{rec_beta.id}/").status_code,
            403,
        )
        self.assertEqual(anon.get(beta_public_path).status_code, 200)
