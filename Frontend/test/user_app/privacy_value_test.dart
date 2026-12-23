import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/account/widgets/privacy_value.dart';
import 'package:wise_investor/apps/user/account/widgets/security_section.dart';
import 'package:wise_investor/apps/user/dashboard/widgets/dashboard_header.dart';

import '../support/fake_auth_service.dart';

void main() {
  testWidgets(
    'privacy value hides by default, reveals on demand, resets on value change',
    (tester) async {
      Widget screen(String value) => MaterialApp(
        home: Scaffold(
          body: SizedBox(
            width: 200,
            child: PrivacyValue(
              value: value,
              kind: PrivacyKind.email,
              label: 'session email',
            ),
          ),
        ),
      );
      await tester.pumpWidget(screen('member@example.test'));
      expect(find.text('m***@e***.test'), findsOneWidget);
      expect(find.text('member@example.test'), findsNothing);
      await tester.tap(find.byTooltip('Show session email'));
      await tester.pump();
      expect(find.text('member@example.test'), findsOneWidget);
      await tester.pumpWidget(screen('other@example.test'));
      expect(find.text('o***@e***.test'), findsOneWidget);
      expect(find.text('other@example.test'), findsNothing);
      expect(tester.takeException(), isNull);
    },
  );
  testWidgets(
    'Security and Session masks signed-in email until explicitly revealed',
    (tester) async {
      final auth = FakeAuthService(
        initialSession: FakeAuthService.authenticatedSession(
          email: 'member@example.test',
        ),
      );
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SecuritySection(
              profile: const UserDisplayProfile(),
              environmentLabel: 'development',
              authService: auth,
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Signed-in Account'), findsOneWidget);
      expect(find.text('m***@e***.test'), findsOneWidget);
      expect(find.text('member@example.test'), findsNothing);
      await tester.tap(find.byTooltip('Show signed-in email'));
      await tester.pumpAndSettle();
      expect(find.text('member@example.test'), findsOneWidget);
      await tester.tap(find.byTooltip('Hide signed-in email'));
      await tester.pumpAndSettle();
      expect(find.text('member@example.test'), findsNothing);
    },
  );

  test('IP and phone masking', () {
    expect(maskPrivateValue('192.0.2.10', PrivacyKind.ip), '192.***.***.10');
    expect(maskPrivateValue('2001:db8::1', PrivacyKind.ip), '****');
    expect(maskPrivateValue('+919876543210', PrivacyKind.phone), '****3210');
  });
}
