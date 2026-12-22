import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/navigation/user_routes.dart';
import 'package:wise_investor/apps/user/screens/user_guest_preview_screen.dart';

void main() {
  testWidgets('guest sees the real dashboard with demo data only', (
    tester,
  ) async {
    await tester.binding.setSurfaceSize(const Size(360, 700));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await HttpOverrides.runZoned(
      () async {
        await tester.pumpWidget(
          const MaterialApp(home: UserGuestPreviewScreen()),
        );
        await tester.pumpAndSettle();
        expect(find.text('Demo data'), findsOneWidget);
        expect(find.text('Portfolio Overview'), findsOneWidget);
        expect(find.byTooltip('Account menu'), findsNothing);
        expect(find.byTooltip('Notifications'), findsNothing);
        expect(find.text('View All Recommendations'), findsNothing);
        expect(find.text('Strategies'), findsNothing);
        expect(find.text('Place order'), findsNothing);
        expect(find.text('Connect broker'), findsNothing);
        expect(find.text('Broker Holdings & Funds'), findsNothing);
        expect(tester.takeException(), isNull);
      },
      createHttpClient: (_) =>
          throw StateError('Guest preview cannot use HTTP'),
    );
  });

  testWidgets('guest can leave the dashboard for sign-in', (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        home: const UserGuestPreviewScreen(),
        routes: {
          UserRoutes.login: (_) =>
              const Scaffold(body: Text('Login test page')),
        },
      ),
    );
    await tester.tap(find.text('Sign in'));
    await tester.pumpAndSettle();
    expect(find.text('Login test page'), findsOneWidget);
    expect(find.text('Demo data'), findsNothing);
  });
  testWidgets('guest can open signup and return to the dashboard', (
    tester,
  ) async {
    await tester.pumpWidget(
      MaterialApp(
        home: const UserGuestPreviewScreen(),
        routes: {
          UserRoutes.register: (_) =>
              Scaffold(appBar: AppBar(title: const Text('Signup test page'))),
        },
      ),
    );
    await tester.tap(find.text('Create account'));
    await tester.pumpAndSettle();
    expect(find.text('Signup test page'), findsOneWidget);
    await tester.tap(find.byTooltip('Back'));
    await tester.pumpAndSettle();
    expect(find.text('Demo data'), findsOneWidget);
  });
}
