import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:wise_investor/core/network/api_client.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/navigation/user_router.dart';
import 'package:wise_investor/apps/user/navigation/user_routes.dart';
import 'package:wise_investor/core/config/app_environment.dart';

import '../support/fake_auth_service.dart';

import 'package:wise_investor/apps/user/screens/organization_landing_screen.dart';

void main() {
  testWidgets('public footer opens global About Us without tenant selection', (
    tester,
  ) async {
    await tester.binding.setSurfaceSize(const Size(1280, 900));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final auth = FakeAuthService(
      initialSession: FakeAuthService.authenticatedSession(),
    );
    final config = AppConfig.fromEnvironment(flavor: AppFlavor.user);
    final requests = <http.Request>[];
    final client = ApiClient(
      config: config,
      authService: auth,
      client: MockClient((request) async {
        requests.add(request);
        return http.Response(
          jsonEncode({
            'success': true,
            'data': {
              'slug': 'about-us',
              'version': 1,
              'title': 'WiseInvestor Global About',
              'summary': 'Platform summary',
              'content_blocks': [
                {'type': 'paragraph', 'text': 'Platform published content'},
              ],
              'published_at': '2026-01-01T00:00:00Z',
              'updated_at': '2026-01-01T00:00:00Z',
              'display_order': 0,
            },
          }),
          200,
          headers: {'content-type': 'application/json'},
        );
      }),
    );
    final router = UserRouter(
      config: config,
      authService: auth,
      apiClient: client,
    );
    await tester.pumpWidget(
      MaterialApp(
        initialRoute: UserRoutes.forOrganizations,
        onGenerateRoute: router.onGenerateRoute,
      ),
    );
    await tester.pumpAndSettle();
    final link = find.text('About us');
    await tester.ensureVisible(link);
    await tester.tap(link);
    await tester.pumpAndSettle();
    expect(find.text('Platform published content'), findsOneWidget);
    expect(find.text('Select an organization'), findsNothing);
    final request = requests.singleWhere(
      (r) => r.url.path.endsWith('/information/pages/about-us/'),
    );
    expect(
      request.url.queryParameters.containsKey('organization_slug'),
      isFalse,
    );
    expect(request.headers.containsKey('Authorization'), isFalse);
  });

  testWidgets('direct organization URL resolves while signed out', (
    tester,
  ) async {
    final router = UserRouter(
      config: AppConfig.fromEnvironment(flavor: AppFlavor.user),
      authService: FakeAuthService(),
    );
    await tester.pumpWidget(
      MaterialApp(
        initialRoute: UserRoutes.forOrganizations,
        onGenerateRoute: router.onGenerateRoute,
      ),
    );
    await tester.pumpAndSettle();
    expect(find.byType(OrganizationLandingScreen), findsOneWidget);
    expect(find.text('Make an enquiry'), findsOneWidget);
    expect(find.textContaining('demo'), findsNothing);
    expect(find.textContaining('Route not found'), findsNothing);
  });

  testWidgets(
    'desktop feature cards have equal heights and align in each row',
    (tester) async {
      await tester.binding.setSurfaceSize(const Size(1280, 900));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      await tester.pumpWidget(
        MaterialApp(home: OrganizationLandingScreen(submit: (_) async {})),
      );
      final cards =
          [
                'Team and client management',
                'Recommendations and strategies',
                'Subscription tiers',
                'Broker connectivity',
                'Static IP inventory',
                'Public information',
              ]
              .map(
                (title) => tester.getRect(
                  find
                      .ancestor(
                        of: find.text(title),
                        matching: find.byType(Container),
                      )
                      .first,
                ),
              )
              .toList();
      for (final offset in [0, 3]) {
        for (final card in cards.skip(offset).take(3)) {
          expect(card.top, closeTo(cards[offset].top, 0.1));
          expect(card.bottom, closeTo(cards[offset].bottom, 0.1));
          expect(card.width, closeTo(cards[offset].width, 0.1));
        }
      }
    },
  );
  for (final width in [360.0, 1280.0]) {
    testWidgets('enquiry form works at width $width', (tester) async {
      await tester.binding.setSurfaceSize(Size(width, 900));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final submissions = <Map<String, String>>[];
      await tester.pumpWidget(
        MaterialApp(
          home: OrganizationLandingScreen(
            submit: (details) async {
              submissions.add(details);
            },
          ),
        ),
      );
      for (final heading in [
        'Platform',
        'Resources',
        'Company',
        'Support',
        'Legal',
      ]) {
        expect(find.text(heading), findsOneWidget);
      }
      await tester.tap(find.text('Make an enquiry'));
      await tester.pumpAndSettle();
      final submit = find.text('Submit enquiry');
      await tester.ensureVisible(submit);
      await tester.tap(submit);
      await tester.pumpAndSettle();
      expect(submissions, isEmpty);
      for (final (label, value) in [
        ('Organization name', 'Example Firm'),
        ('Contact name', 'Example Person'),
        ('Work email', 'contact@example.test'),
      ]) {
        final field = find.widgetWithText(TextFormField, label);
        await tester.ensureVisible(field);
        await tester.enterText(field, value);
      }
      await tester.ensureVisible(submit);
      await tester.tap(submit);
      await tester.pumpAndSettle();
      expect(submissions, isEmpty);
      expect(find.text('Required'), findsNWidgets(2));
      for (final (label, value) in [
        ('Phone', '  +91 9000000000  '),
        ('Tell us about your requirements', '  Tenant workspace  '),
      ]) {
        final field = find.widgetWithText(TextFormField, label);
        await tester.ensureVisible(field);
        await tester.enterText(field, value);
      }
      await tester.ensureVisible(submit);
      await tester.tap(submit);
      await tester.pumpAndSettle();
      expect(submissions.single['email'], 'contact@example.test');
      expect(submissions.single['phone'], '+91 9000000000');
      expect(submissions.single['requirements'], 'Tenant workspace');
      expect(find.text('Enquiry received'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  }
}
