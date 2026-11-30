import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/admin/app/admin_app.dart';
import 'package:wise_investor/apps/admin/app/admin_theme.dart';
import 'package:wise_investor/apps/admin/navigation/admin_router.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/core/config/app_environment.dart';

void main() {
  testWidgets('AdminApp renders Admin placeholder screen and shared brand theme', (
    WidgetTester tester,
  ) async {
    await tester.pumpWidget(AdminApp());

    expect(find.text('Admin App'), findsOneWidget);
    expect(find.text('WiseInvestor Admin Application'), findsOneWidget);
    expect(find.text('User App'), findsNothing);

    final materialApp = tester.widget<MaterialApp>(find.byType(MaterialApp));
    expect(materialApp.title, 'WiseInvestor Admin');
    expect(
      materialApp.theme?.colorScheme.primary,
      AdminTheme.light.colorScheme.primary,
    );
    expect(
      materialApp.darkTheme?.colorScheme.primary,
      AdminTheme.dark.colorScheme.primary,
    );
    expect(
      AdminTheme.light.colorScheme.primary,
      equals(UserTheme.light.colorScheme.primary),
    );
  });

  testWidgets('AdminRouter handles unknown routes cleanly', (
    WidgetTester tester,
  ) async {
    final router = AdminRouter(
      config: AppConfig.fromEnvironment(flavor: AppFlavor.admin),
    );

    await tester.pumpWidget(
      MaterialApp(
        theme: AdminTheme.light,
        initialRoute: '/missing-route',
        onGenerateRoute: router.onGenerateRoute,
        onUnknownRoute: router.onUnknownRoute,
      ),
    );

    expect(
      find.text('Route not found in Admin App: /missing-route'),
      findsOneWidget,
    );
  });
}
