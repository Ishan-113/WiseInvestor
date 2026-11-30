import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/admin/app/admin_theme.dart';
import 'package:wise_investor/apps/admin/navigation/admin_router.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/apps/user/navigation/user_router.dart';
import 'package:wise_investor/core/authentication/auth_service.dart';
import 'package:wise_investor/core/config/app_environment.dart';

Widget authTestApp({
  required AuthService authService,
  required AppFlavor flavor,
  required String initialRoute,
  ThemeData? theme,
}) {
  final config = AppConfig.fromEnvironment(flavor: flavor);
  final appTheme =
      theme ?? (flavor == AppFlavor.user ? UserTheme.light : AdminTheme.light);

  if (flavor == AppFlavor.user) {
    final router = UserRouter(config: config, authService: authService);
    return MaterialApp(
      theme: appTheme,
      initialRoute: initialRoute,
      onGenerateRoute: router.onGenerateRoute,
      onUnknownRoute: router.onUnknownRoute,
    );
  }

  final router = AdminRouter(config: config, authService: authService);
  return MaterialApp(
    theme: appTheme,
    initialRoute: initialRoute,
    onGenerateRoute: router.onGenerateRoute,
    onUnknownRoute: router.onUnknownRoute,
  );
}

Future<void> pumpAuthFrame(WidgetTester tester) async {
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 50));
  await tester.pump();
}

/// Taps a control inside the scrollable auth scaffold.
Future<void> tapAuth(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await pumpAuthFrame(tester);
  await tester.tap(finder);
  await pumpAuthFrame(tester);
}

/// Taps a navigation control and waits for the destination route to settle.
Future<void> tapAuthNavigation(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await pumpAuthFrame(tester);
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

Finder fieldAt(int index) => find.byType(TextFormField).at(index);

Future<void> enterField(WidgetTester tester, int index, String text) async {
  await tester.enterText(fieldAt(index), text);
  await tester.pump();
}

String fieldText(WidgetTester tester, int index) {
  return tester.widget<TextFormField>(fieldAt(index)).controller?.text ?? '';
}
