import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/screens/user_landing_screen.dart';
import 'package:wise_investor/core/organizations/organization_model.dart';

void main() {
  testWidgets('RMB landing has no fictional portfolio or demo footer', (
    tester,
  ) async {
    await tester.pumpWidget(
      const MaterialApp(
        home: UserLandingScreen(
          organization: OrganizationSummary(id: 11, name: 'RMB', slug: 'rmb'),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Your investing workspace'), findsOneWidget);
    expect(find.text('Portfolio preview'), findsNothing);
    expect(find.text('ILLUSTRATIVE BALANCE'), findsNothing);
    expect(find.text('Dashboard preview uses demo data.'), findsNothing);
  });

  testWidgets('Other tenants retain labeled preview', (tester) async {
    await tester.pumpWidget(
      const MaterialApp(
        home: UserLandingScreen(
          organization: OrganizationSummary(
            id: 10,
            name: 'Other',
            slug: 'other',
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Portfolio preview'), findsOneWidget);
    expect(find.text('Dashboard preview uses demo data.'), findsOneWidget);
    expect(find.text('Your investing workspace'), findsNothing);
  });
}
