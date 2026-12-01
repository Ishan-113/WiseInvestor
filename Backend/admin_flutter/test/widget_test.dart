import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:wiseinvestor_admin/main.dart';
import 'package:wiseinvestor_admin/screens/admin_shell.dart';
import 'package:wiseinvestor_admin/services/api_client.dart';
import 'package:wiseinvestor_admin/theme/glass_theme.dart';

class FakeAdminApiClient extends AdminApiClient {
  @override
  bool get isAuthenticated => true;

  @override
  bool get isPlatformSuperAdmin => true;

  @override
  String get userDisplayName => 'Super Admin';

  @override
  String get userEmail => 'admin@wiseinvestor.in';

  @override
  Future<List<Map<String, dynamic>>> fetchOrganizations({String search = ''}) async => [
        {
          'id': 1,
          'name': 'WiseInvestor Demo Org',
          'code': 'WISEINV',
          'slug': 'wiseinv',
          'is_active': true,
          'is_platform_org': false,
          'member_count': 4,
        },
        {
          'id': 2,
          'name': 'ACMW Org',
          'code': 'ACMW',
          'slug': 'acmw',
          'is_active': true,
          'is_platform_org': false,
          'member_count': 2,
        },
      ];

  @override
  Future<List<Map<String, dynamic>>> fetchBrokers({int? organizationId}) async => [
        {
          'id': 10,
          'organization_id': organizationId ?? 1,
          'organization_code': organizationId == 2 ? 'ACMW' : 'WISEINV',
          'broker_code': 'ZERODHA',
          'broker_name': 'Zerodha',
          'is_active': true,
          'supports_orders': true,
          'supports_quotes': true,
          'supports_websocket': false,
        },
      ];

  @override
  Future<List<Map<String, dynamic>>> fetchOrganizationMembers(int orgId) async => [
        {
          'id': 1,
          'organization_id': orgId,
          'user_id': orgId == 2 ? 5 : 2,
          'user_email': orgId == 2 ? 'acmw.admin@test.in' : 'wise.admin@test.in',
          'user_full_name': 'Org Admin',
          'role_name': 'ADMIN',
          'is_active': true,
        },
      ];

  @override
  Future<PaginatedList> fetchUsersPaginated({
    int? organizationId,
    String search = '',
    String role = '',
    int page = 1,
    int pageSize = 20,
  }) async =>
      const PaginatedList(
        items: [
          {
            'id': 2,
            'email': 'wise.admin@test.in',
            'full_name': 'Wise Admin',
            'is_active': true,
            'is_verified': true,
            'roles': ['ADMIN'],
            'organizations': [
              {'organization_code': 'WISEINV', 'role_name': 'ADMIN'}
            ],
          }
        ],
        count: 1,
        currentPage: 1,
        totalPages: 1,
      );

  @override
  Future<List<Map<String, dynamic>>> fetchRecommendations({int? organizationId}) async =>
      const [];

  @override
  Future<List<Map<String, dynamic>>> fetchAuditLogs({int? organizationId}) async =>
      const [];
}

void main() {
  testWidgets('Login screen renders Glassmorphism Admin Console', (tester) async {
    await tester.pumpWidget(WiseInvestorAdminApp(api: AdminApiClient()));
    expect(find.text('Admin Console'), findsOneWidget);
    expect(find.text('Sign In'), findsOneWidget);
  });

  testWidgets('AdminShell renders Dashboard, Brokers Org->Admin dropdowns, and Users filters',
      (tester) async {
    tester.view.physicalSize = const Size(1440, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);

    await tester.pumpWidget(
      MaterialApp(
        theme: buildGlassTheme(),
        home: AdminShell(api: FakeAdminApiClient()),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Dashboard'), findsWidgets);
    expect(find.text('Django Admin'), findsOneWidget);
    expect(find.text('2 active tenants'), findsOneWidget);

    // Navigate to Brokers and test cascading Organization -> Admin dropdowns
    await tester.tap(find.text('Brokers').first);
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('brokerOrgDropdown')), findsOneWidget);
    expect(find.byKey(const Key('brokerAdminDropdown')), findsOneWidget);

    await tester.tap(find.byKey(const Key('brokerOrgDropdown')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('ACMW Org (ACMW)').last);
    await tester.pumpAndSettle();

    expect(find.text('1 admin(s)'), findsOneWidget);

    // Navigate to Users & verify Role Filter + User row render
    await tester.tap(find.text('Users & Profiles').first);
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('usersRoleFilter')), findsOneWidget);
    expect(find.text('wise.admin@test.in'), findsOneWidget);
  });
}
