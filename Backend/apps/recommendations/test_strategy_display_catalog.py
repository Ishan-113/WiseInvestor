"""Display catalog is metadata, not assignment or execution authority."""
from datetime import timedelta, date
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate
from apps.accounts.models import User, Role
from apps.accounts.services import ensure_default_role
from apps.organizations.models import Organization, OrganizationMembership
from .options_radar.api import AssignedStrategySignals
from .strategy_models import StrategyDefinition, StrategyAssignment, StrategyPreference, StrategyScan, HybridResearchRun


class StrategyDisplayCatalogTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name='Catalog A', slug='catalog-a', code='CAT-A')
        self.other = Organization.objects.create(name='Catalog B', slug='catalog-b', code='CAT-B')
        self.user = User.objects.create_user(email='catalog@example.test', password='fixture', is_verified=True)
        self.member = OrganizationMembership.objects.create(organization=self.org, user=self.user,
            role=ensure_default_role(Role.RoleName.ORG_MEMBER), signup_plan='GOLD')
        self.options = StrategyDefinition.objects.create(organization=self.org, code='options-radar',
            name='Options Radar', version='fixture', enabled=True)
        StrategyDefinition.objects.create(organization=self.other, code='foreign-private', name='Foreign private catalog row')
        HybridResearchRun.objects.create(organization=self.org, fingerprint='b'*64, version='fixture',
            scope='archive', capital=100000, start=date(2022,1,3), end=date(2026,11,13),
            summary={'private': 'RA_ONLY_SUMMARY'}, ledger=[{'private': 'RA_ONLY_LEDGER'}], published=True)
        self.factory = APIRequestFactory()

    def feed(self):
        request = self.factory.get('/api/v1/recommendations/strategy-signals/', HTTP_X_ORGANIZATION_ID=str(self.org.pk))
        force_authenticate(request, self.user)
        return AssignedStrategySignals.as_view()(request)

    def test_named_metadata_does_not_grant_access_or_publish_research(self):
        response = self.feed()
        data = response.data['data']
        rows = {row['code']: row for row in data['catalog']}
        self.assertEqual(list(rows), ['v55-long', 'v55-hybrid', 'options-radar'])
        self.assertEqual(rows['v55-long']['name'], 'V55 Long')
        self.assertEqual(rows['v55-hybrid']['name'], 'V55 Hybrid')
        self.assertFalse(rows['v55-hybrid']['available'])
        self.assertEqual(rows['v55-hybrid']['status'], 'Investor publication not enabled; analyst scanner is separate.')
        self.assertFalse(rows['options-radar']['available'])
        self.assertNotIn('RA_ONLY_', str(data))
        self.assertNotIn('Foreign private catalog row', str(data))
        self.assertEqual(data['signals'], [])
        self.assertEqual(data['strategies'], [])
        self.assertEqual(StrategyDefinition.objects.filter(code='v55-hybrid').count(), 0)
        self.assertIn('no-store', response['Cache-Control'])

    @override_settings(RADAR_APPROVED_LIVE_ORGANIZATIONS=['catalog-a'])
    def test_assigned_enabled_options_signals_stay_read_only_and_selected(self):
        from .options_radar.engine import VERSION
        self.options.version = VERSION
        self.options.save(update_fields=['version'])
        StrategyAssignment.objects.create(strategy=self.options, membership=self.member)
        now = timezone.now()
        StrategyScan.objects.create(strategy=self.options, version=VERSION, symbol='SYNTHETIC',
            observed_at=now, expires_at=now+timedelta(minutes=1), source='kite-radar-live',
            result={'best': {'name': 'fixture-only'}, 'verified_live': True, 'confirmed': True}, status='published', published_at=now, published_by=self.user)
        StrategyScan.objects.create(strategy=self.options, version=VERSION, symbol='OFFLINE',
            observed_at=now, expires_at=now+timedelta(minutes=1), source='fixture',
            result={'verified_live': False, 'confirmed': True}, status='published', published_at=now, published_by=self.user)
        before = self.feed().data['data']
        rows = {row['code']: row for row in before['catalog']}
        self.assertTrue(rows['options-radar']['available'])
        self.assertEqual([s['strategy'] for s in before['signals']], ['options-radar'])
        self.assertFalse(before['signals'][0]['execution_enabled'])
        StrategyPreference.objects.create(membership=self.member, codes=['v55-long'], completed=True)
        after = self.feed().data['data']
        rows = {row['code']: row for row in after['catalog']}
        self.assertFalse(rows['options-radar']['available'])
        self.assertEqual(after['signals'], [])
        self.assertEqual(after['strategies'], [])

    def test_hybrid_requires_assigned_current_approved_plan_without_execution(self):
        from .hybrid_v55.engine import VERSION
        definition = StrategyDefinition.objects.create(organization=self.org, code="v55-hybrid",
            name="V55 Hybrid", version=VERSION, enabled=True)
        now = timezone.now()
        for symbol, source, result in (
                ("VALID", "kite-hybrid-verified", {"confirmed": True, "entry": 100, "stop": 95, "target": 110}),
                ("SIMULATION", "fixture", {"confirmed": True, "entry": 100, "stop": 95, "target": 110}),
                ("INVALID", "kite-hybrid-verified", {"confirmed": True, "entry": 100, "stop": 105, "target": 110})):
            StrategyScan.objects.create(strategy=definition, version=VERSION, symbol=symbol,
                observed_at=now, expires_at=now+timedelta(minutes=1), source=source,
                result=result, status="published", published_at=now, published_by=self.user)
        self.assertEqual(self.feed().data["data"]["signals"], [])
        StrategyAssignment.objects.create(strategy=definition, membership=self.member)
        self.assertEqual(self.feed().data["data"]["signals"], [])
        from apps.subscriptions.models import SubscriptionPlan, UserSubscription
        plan=SubscriptionPlan.objects.create(organization=self.org,plan_name="Fixture",plan_code="CATFIX",price=100)
        UserSubscription.objects.create(user=self.user,subscription_plan=plan,
            start_date=now-timedelta(days=1),end_date=now+timedelta(days=1),status="ACTIVE")
        data = self.feed().data["data"]
        self.assertTrue(next(r for r in data["catalog"] if r["code"]=="v55-hybrid")["available"])
        self.assertEqual([r["symbol"] for r in data["signals"]], ["VALID"])
        self.assertFalse(data["signals"][0]["execution_enabled"])
        StrategyPreference.objects.create(membership=self.member, codes=["v55-long"], completed=True)
        self.assertEqual(self.feed().data["data"]["signals"], [])

    def test_pending_and_free_are_not_converted_to_access(self):
        StrategyPreference.objects.create(membership=self.member, codes=[], completed=False)
        rows = {row['code']: row for row in self.feed().data['data']['catalog']}
        self.assertFalse(rows['v55-long']['available'])
        self.member.signup_plan = 'FREE'
        self.member.save(update_fields=['signup_plan'])
        response = self.feed()
        self.assertEqual(response.status_code, 403)
        self.assertNotIn('catalog', str(response.data))

    def test_legacy_v55_access_is_preserved_with_explicit_definition(self):
        from .preferences import v55_selected
        definition = StrategyDefinition.objects.create(organization=self.org, code='v55-long',
            name='V55 Long', enabled=True)
        def row():
            return next(r for r in self.feed().data['data']['catalog'] if r['code'] == 'v55-long')
        self.assertTrue(v55_selected(self.user, self.org.pk))
        self.assertTrue(row()['available'])
        self.assertTrue(row()['details_available'])
        definition.enabled = False
        definition.save(update_fields=['enabled'])
        # Legacy entitlement must follow the existing V55 feed/review rule, not
        # custom-strategy assignment policy. The definition is not changed by UI.
        self.assertTrue(row()['available'])
        pref = StrategyPreference.objects.create(membership=self.member, codes=[], completed=True)
        self.assertFalse(v55_selected(self.user, self.org.pk))
        self.assertFalse(row()['available'])
        self.assertFalse(row()['details_available'])
        pref.codes = ['v55-long']
        pref.save(update_fields=['codes'])
        self.assertTrue(row()['available'])

    def test_standalone_archive_access_without_tenant_signals(self):
        from .v55.ledger import V55Ledger
        from .v55.api import PaperFeed
        solo = User.objects.create_user(email='standalone@example.test', password='fixture', is_verified=True)
        def call(view, url):
            request = self.factory.get(url)
            force_authenticate(request, solo)
            return view.as_view()(request)
        self.assertEqual(call(V55Ledger, '/api/v1/recommendations/v55-ledger/?kind=archive').status_code, 200)
        data = call(AssignedStrategySignals, '/api/v1/recommendations/strategy-signals/').data['data']
        self.assertEqual([r['code'] for r in data['catalog']], ['v55-long'])
        self.assertTrue(data['catalog'][0]['details_available'])
        self.assertFalse(data['catalog'][0]['available'])
        self.assertEqual(data['signals'], [])
        self.assertEqual(data['strategies'], [])
        self.assertEqual(call(PaperFeed, '/api/v1/recommendations/v55-paper/').data['data'], [])
        OrganizationMembership.objects.create(organization=self.org, user=solo,
            role=ensure_default_role(Role.RoleName.ORG_MEMBER), signup_plan='GOLD')
        OrganizationMembership.objects.create(organization=self.other, user=solo,
            role=ensure_default_role(Role.RoleName.ORG_MEMBER), signup_plan='GOLD')
        self.assertEqual(call(AssignedStrategySignals, '/api/v1/recommendations/strategy-signals/').data['data']['catalog'], [])

    def test_custom_strategy_metadata_only_for_assigned_scope(self):
        custom = StrategyDefinition.objects.create(organization=self.org, code='custom-fixture',
            name='Assigned fixture', enabled=True)
        StrategyDefinition.objects.create(organization=self.org, code='private-fixture',
            name='Private fixture', enabled=True)
        StrategyAssignment.objects.create(strategy=custom, membership=self.member)
        data = self.feed().data['data']
        self.assertIn('Assigned fixture', str(data))
        self.assertNotIn('Private fixture', str(data))
        StrategyPreference.objects.create(membership=self.member, codes=['v55-long'], completed=True)
        self.assertNotIn('Assigned fixture', str(self.feed().data['data']))
