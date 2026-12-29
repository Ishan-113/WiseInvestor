import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/navigation/user_routes.dart';
import 'package:wise_investor/apps/user/screens/user_landing_screen.dart';

void main() {
  for (final width in [360.0, 1280.0]) {
    testWidgets('landing links work at width $width', (tester) async {
      await tester.binding.setSurfaceSize(Size(width, 900));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final paths = {
        'Create account': UserRoutes.register,
        'Sign in': UserRoutes.login,
        'Create account': UserRoutes.register,
        'Questions and answers': UserRoutes.informationFaqs,
        'Forgot password?': UserRoutes.passwordRecovery,
      };
      await tester.pumpWidget(
        MaterialApp(
          home: const UserLandingScreen(),
          routes: {
            for (final path in paths.values)
              path: (_) => Scaffold(body: Text(path)),
          },
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Demo data'), findsNothing);
      expect(find.text('ILLUSTRATIVE BALANCE'), findsOneWidget);
      expect(find.textContaining('not actual performance'), findsOneWidget);
      expect(find.text('Strategy signals'), findsOneWidget);
      expect(find.text('Paper strategies'), findsNothing);
      expect(find.text('Cookie & browser storage policy'), findsOneWidget);
      expect(find.text('Investor Charter'), findsOneWidget);
      expect(find.text('Explore as guest'), findsNothing);
      expect(find.text('Guest dashboard'), findsNothing);
      for (final heading in [
        'Platform',
        'Resources',
        'Company',
        'Support',
        'Legal',
      ]) {
        expect(find.text(heading), findsOneWidget);
      }
      for (final entry in paths.entries) {
        final button = find.text(entry.key);
        await tester.ensureVisible(button);
        await tester.tap(button);
        await tester.pumpAndSettle();
        expect(find.text(entry.value), findsOneWidget);
        Navigator.of(tester.element(find.text(entry.value))).pop();
        await tester.pumpAndSettle();
      }
      expect(tester.takeException(), isNull);
    });
  }
}
