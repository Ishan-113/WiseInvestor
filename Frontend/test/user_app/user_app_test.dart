import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/app/user_app.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/apps/user/navigation/user_router.dart';
import 'package:wise_investor/core/config/app_environment.dart';

void main() {
  testWidgets('UserApp renders User placeholder screen and light/dark themes', (
    WidgetTester tester,
  ) async {
    await tester.pumpWidget(UserApp());

    expect(find.text('User App'), findsOneWidget);
    expect(find.text('WiseInvestor User Application'), findsOneWidget);
    expect(find.text('Admin App'), findsNothing);

    final materialApp = tester.widget<MaterialApp>(find.byType(MaterialApp));
    expect(materialApp.title, 'WiseInvestor');
    expect(
      materialApp.theme?.colorScheme.primary,
      UserTheme.light.colorScheme.primary,
    );
    expect(
      materialApp.darkTheme?.colorScheme.primary,
      UserTheme.dark.colorScheme.primary,
    );
  });

  testWidgets('UserRouter handles unknown routes cleanly', (
    WidgetTester tester,
  ) async {
    final router = UserRouter(
      config: AppConfig.fromEnvironment(flavor: AppFlavor.user),
    );

    await tester.pumpWidget(
      MaterialApp(
        theme: UserTheme.light,
        initialRoute: '/missing-route',
        onGenerateRoute: router.onGenerateRoute,
        onUnknownRoute: router.onUnknownRoute,
      ),
    );

    expect(
      find.text('Route not found in User App: /missing-route'),
      findsOneWidget,
    );
  });
}
