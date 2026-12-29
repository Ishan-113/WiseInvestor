import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/information/widgets/tenant_policy_links.dart';

void main() {
  testWidgets('policy links use exactly the specified tenant and no action on render', (tester) async {
    String? destination;
    await tester.pumpWidget(
      MaterialApp(
        home: const Scaffold(
          body: TenantPolicyLinks(organizationSlug: 'alpha-tenant', includeRefund: true),
        ),
        onGenerateRoute: (settings) {
          destination = settings.name;
          return MaterialPageRoute<void>(builder: (_) => const Scaffold());
        },
      ),
    );
    expect(destination, isNull);
    expect(find.text('Refund & cancellation policy'), findsOneWidget);
    await tester.tap(find.text('Cookie & browser storage policy'));
    await tester.pumpAndSettle();
    expect(destination, '/p/alpha-tenant/information/page/cookie-policy');
  });

  testWidgets('unselected tenant has no policy links', (tester) async {
    await tester.pumpWidget(
      const MaterialApp(home: Scaffold(body: TenantPolicyLinks(organizationSlug: null))),
    );
    expect(find.byType(TextButton), findsNothing);
  });

  testWidgets('registration omits checkout-specific refund link', (tester) async {
    await tester.pumpWidget(
      const MaterialApp(home: Scaffold(body: TenantPolicyLinks(organizationSlug: 'beta-tenant'))),
    );
    expect(find.text('Privacy policy'), findsOneWidget);
    expect(find.text('Terms & conditions'), findsOneWidget);
    expect(find.text('Refund & cancellation policy'), findsNothing);
  });
}
