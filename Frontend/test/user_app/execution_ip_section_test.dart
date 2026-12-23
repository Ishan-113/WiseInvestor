import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:wise_investor/apps/user/account/widgets/execution_ip_section.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/network/api_client.dart';
import 'package:wise_investor/core/organizations/organization_context_controller.dart';
import 'package:wise_investor/core/organizations/organization_model.dart';

import '../support/fake_auth_service.dart';

const _config = AppConfig(
  environment: AppEnvironment.development,
  flavor: AppFlavor.user,
  apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
);

const _alpha = OrganizationSummary(
  id: 11,
  slug: 'alpha',
  name: 'Alpha',
  code: 'ALPHA',
);
const _beta = OrganizationSummary(
  id: 22,
  slug: 'beta',
  name: 'Beta',
  code: 'BETA',
);

http.Response _response(String status, {String? ip}) => http.Response(
  jsonEncode({
    'success': true,
    'data': {
      'status': status,
      'ip': ip,
      'proxy_host': 'anything-private.invalid',
    },
  }),
  200,
);

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));
  testWidgets('Free membership cannot request an IP', (tester) async {
    final auth = FakeAuthService(
      initialSession: FakeAuthService.authenticatedSession().copyWith(
        user: {
          'id': 7,
          'organizations': [
            {
              'organization_id': 11,
              'organization_slug': 'alpha',
              'signup_plan_tier': 'FREE',
            },
          ],
        },
      ),
    );
    final orgs = OrganizationContextController(
      initialSelectedOrganization: _alpha,
    );
    var calls = 0;
    final api = ApiClient(
      config: _config,
      authService: auth,
      client: MockClient((_) async {
        calls++;
        return _response('assigned', ip: '192.0.2.123');
      }),
    );
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: ExecutionIpSection(
            apiClient: api,
            authService: auth,
            organizationContext: orgs,
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.textContaining('No static IP is assigned'), findsOneWidget);
    expect(find.textContaining('Silver, Gold or Platinum'), findsOneWidget);
    expect(find.text('Request a static IP'), findsNothing);
    expect(calls, 0);
  });

  testWidgets(
    'requests once for the active org and drops stale results on org switch',
    (tester) async {
      final auth = FakeAuthService(
        initialSession: FakeAuthService.authenticatedSession().copyWith(
          user: {
            'id': 7,
            'organizations': [
              {'organization_id': 11, 'organization_slug': 'alpha'},
              {'organization_id': 22, 'organization_slug': 'beta'},
            ],
          },
        ),
      );
      final organizations = OrganizationContextController(
        initialOrganizations: [_alpha, _beta],
        initialSelectedOrganization: _alpha,
      );
      final delayedPost = Completer<http.Response>();
      final calls = <(String, String?)>[];
      final api = ApiClient(
        config: _config,
        authService: auth,
        client: MockClient((request) async {
          expect(request.url.path, '/api/v1/organizations/execution-ip/');
          expect(request.headers['Authorization'], startsWith('Bearer '));
          final slug = request.headers['X-Organization-Slug'];
          calls.add((request.method, slug));
          if (request.method == 'POST') {
            expect(jsonDecode(request.body), isEmpty);
            return delayedPost.future;
          }
          if (slug == 'beta') return _response('assigned', ip: '93.184.216.34');
          return _response('available');
        }),
      );
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: ExecutionIpSection(
              apiClient: api,
              authService: auth,
              organizationContext: organizations,
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      final action = find.text('Request a static IP');
      expect(action, findsOneWidget);
      expect(calls, [('GET', 'alpha')]);
      await tester.tap(action);
      await tester.tap(action);
      await tester.pump();
      expect(calls, [('GET', 'alpha'), ('POST', 'alpha')]);

      await organizations.selectOrganization(_beta);
      await tester.pumpAndSettle();
      expect(find.text('93.***.***.34'), findsOneWidget);
      expect(find.text('93.184.216.34'), findsNothing);
      expect(find.byTooltip('Copy execution IP'), findsOneWidget);
      await tester.tap(find.byTooltip('Show execution IP'));
      await tester.pumpAndSettle();
      expect(find.text('93.184.216.34'), findsOneWidget);
      await tester.tap(find.byTooltip('Hide execution IP'));
      await tester.pumpAndSettle();
      expect(find.text('93.184.216.34'), findsNothing);
      expect(find.text('anything-private.invalid'), findsNothing);
      expect(action, findsNothing);

      delayedPost.complete(_response('requested'));
      await tester.pumpAndSettle();
      expect(calls, [('GET', 'alpha'), ('POST', 'alpha'), ('GET', 'beta')]);
      expect(find.text('93.***.***.34'), findsOneWidget);
      expect(find.text('93.184.216.34'), findsNothing);
      expect(find.text('Request pending'), findsNothing);
    },
  );

  testWidgets(
    'does not load an IP for an organization outside the session membership',
    (tester) async {
      final auth = FakeAuthService(
        initialSession: FakeAuthService.authenticatedSession().copyWith(
          user: {
            'id': 7,
            'organizations': [
              {'organization_id': 11, 'organization_slug': 'alpha'},
            ],
          },
        ),
      );
      final organizations = OrganizationContextController(
        initialSelectedOrganization: _beta,
      );
      final api = ApiClient(
        config: _config,
        authService: auth,
        client: MockClient((_) async => throw StateError('no request allowed')),
      );
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: ExecutionIpSection(
              apiClient: api,
              authService: auth,
              organizationContext: organizations,
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(
        find.text('No execution IP is available for this membership.'),
        findsOneWidget,
      );
      expect(find.text('Request a static IP'), findsNothing);
    },
  );
}
