import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:wise_investor/apps/user/account/data/broker_repository.dart';
import 'package:wise_investor/apps/user/account/screens/account_workspace.dart';
import 'package:wise_investor/apps/user/dashboard/widgets/dashboard_header.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/network/api_client.dart';
import 'package:wise_investor/core/organizations/organization_context_controller.dart';
import 'package:wise_investor/core/organizations/organization_model.dart';

import '../support/fake_auth_service.dart';

void main() {
  for (final width in [390.0, 1280.0]) {
    for (final tier in ['GOLD', 'FREE']) {
      testWidgets('$tier account strategy access at $width', (tester) async {
        SharedPreferences.setMockInitialValues({});
        await tester.binding.setSurfaceSize(Size(width, 900));
        addTearDown(() => tester.binding.setSurfaceSize(null));
        const org = OrganizationSummary(id: 7, name: 'Alpha', slug: 'alpha');
        final scope = OrganizationContextController(
          initialOrganizations: [org],
          initialSelectedOrganization: org,
        );
        addTearDown(scope.dispose);
        final brokers = MockBrokerRepository();
        addTearDown(brokers.dispose);
        final auth = FakeAuthService(
          initialSession: FakeAuthService.authenticatedSession(),
        );
        final posts = <Map<String, dynamic>>[];
        var reads = 0;
        var selected = 'V55 Long';
        final api = ApiClient(
          config: const AppConfig(
            environment: AppEnvironment.development,
            flavor: AppFlavor.user,
            apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
          ),
          authService: auth,
          client: MockClient((request) async {
            expect(
              request.url.path,
              endsWith('/recommendations/strategy-preferences/'),
            );
            expect(request.headers['X-Organization-ID'], '7');
            expect(tier, 'GOLD');
            final data = <String, dynamic>{
              'questions': [
                {
                  'id': 'risk',
                  'title': 'Risk experience?',
                  'options': [
                    {'id': 'avoid', 'label': 'Avoid losses'},
                  ],
                },
              ],
              'questionnaire_version': 3,
              'completed': true,
              'selected_name': selected,
              'broker_required': false,
            };
            if (request.method == 'POST') {
              final body = jsonDecode(request.body) as Map<String, dynamic>;
              posts.add(body);
              if (body['action'] == 'preview') {
                data['match'] = {
                  'code': null,
                  'name': 'No available match',
                  'reasons': ['Risk screen'],
                  'matches': [],
                };
              } else {
                expect(body['selected_codes'], isEmpty);
                selected = 'No strategy assigned';
                data['selected_name'] = selected;
              }
            } else {
              reads++;
            }
            return http.Response(
              jsonEncode({'success': true, 'data': data}),
              200,
            );
          }),
        );
        await tester.pumpWidget(
          MaterialApp(
            home: Scaffold(
              body: SingleChildScrollView(
                child: AccountWorkspace(
                  profile: const UserDisplayProfile(
                    displayName: 'Fixture Investor',
                    email: 'fixture@example.test',
                    initials: 'FI',
                  ),
                  environmentLabel: 'development',
                  brokerRepository: brokers,
                  apiClient: api,
                  organizationContext: scope,
                  selectedSignupTier: tier,
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();
        if (tier == 'FREE') {
          expect(find.text('Retake questionnaire'), findsNothing);
          expect(reads, 0);
          return;
        }
        expect(find.text('V55 Long'), findsOneWidget);
        final retake = find.text('Retake questionnaire');
        await tester.ensureVisible(retake);
        await tester.tap(retake);
        await tester.pumpAndSettle();
        expect(find.text('Find your strategy'), findsOneWidget);
        await tester.ensureVisible(find.text('Avoid losses'));
        await tester.tap(find.text('Avoid losses'));
        await tester.pumpAndSettle();
        await tester.ensureVisible(find.text('Find my match'));
        await tester.tap(find.text('Find my match'));
        await tester.pumpAndSettle();
        final confirm = find.text('Continue without a strategy');
        await tester.ensureVisible(confirm);
        await tester.tap(confirm);
        await tester.pumpAndSettle();
        expect(posts.map((p) => p['action']), ['preview', 'confirm']);
        expect(posts.last['answers'], {'risk': 'avoid'});
        expect(find.text('No strategy assigned'), findsOneWidget);
        expect(reads, greaterThanOrEqualTo(3));
      });
    }
  }
}
