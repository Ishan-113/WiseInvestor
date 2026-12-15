import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:wise_investor/apps/user/app/user_app.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/apps/user/dashboard/models/user_dashboard_models.dart';
import 'package:wise_investor/apps/user/dashboard/widgets/asset_allocation_section.dart';
import 'package:wise_investor/apps/user/dashboard/widgets/portfolio_performance_section.dart';
import 'package:wise_investor/apps/user/dashboard/widgets/recent_activity_section.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/shared/authentication/auth_gate.dart';
import 'package:wise_investor/shared/components/components.dart';
import 'package:wise_investor/shared/themes/theme_controller.dart';
import 'package:wise_investor/user_dashboard_preview_main.dart';

import '../support/authenticated_bootstrap.dart';
import '../support/fake_auth_service.dart';

class _ForbiddenHttpOverrides extends HttpOverrides {
  @override
  HttpClient createHttpClient(SecurityContext? context) {
    throw StateError('Preview must not perform any network requests.');
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('UserDashboardPreviewApp (Development-Only Preview)', () {
    testWidgets(
      'renders dashboard directly without authentication or network requests',
      (WidgetTester tester) async {
        SharedPreferences.setMockInitialValues(<String, Object>{});

        await HttpOverrides.runZoned(() async {
          await tester.pumpWidget(
            UserDashboardPreviewApp(clock: () => DateTime(2026, 11, 30, 10, 0)),
          );
          await tester.pumpAndSettle();
        }, createHttpClient: _ForbiddenHttpOverrides().createHttpClient);

        // No AuthGate or Sign out button in isolated preview
        expect(find.byType(AuthGate), findsNothing);
        expect(find.text('Sign out'), findsNothing);
        expect(find.text('Sign in to your account'), findsNothing);

        // Keep one preview indicator and a subtle simulated-data disclosure.
        expect(find.text('DEMO PREVIEW — NOT AUTHENTICATED'), findsNothing);
        expect(find.text('Preview Mode'), findsOneWidget);
        expect(find.text('Preview Mode (Unauthenticated)'), findsNothing);
        expect(find.text('Good morning, Aarav Mehta (Demo)'), findsNothing);
        expect(
          find.textContaining('demo.preview@wiseinvestor.local'),
          findsNothing,
        );
        expect(find.text('Demo Data'), findsNothing);
        expect(find.textContaining('not live market data'), findsOneWidget);

        // Deterministic mock portfolio figures
        expect(find.text('Portfolio Overview'), findsOneWidget);
        expect(find.text('CURRENT PORTFOLIO VALUE'), findsOneWidget);
        expect(find.text('₹12,65,000.00'), findsWidgets);
        expect(find.text('Available Funds'), findsOneWidget);
        expect(find.text('₹2,45,000.00'), findsOneWidget);
        expect(find.text('+₹1,65,000.00'), findsOneWidget);
        expect(find.text('Latest Recommendations'), findsOneWidget);
        expect(find.text('Active Executions'), findsOneWidget);
        expect(find.text('My Positions'), findsOneWidget);
        expect(find.text('Recent Activity'), findsOneWidget);
      },
    );

    testWidgets(
      'supports Light and Dark themes and interactive theme switching',
      (WidgetTester tester) async {
        SharedPreferences.setMockInitialValues(<String, Object>{
          ThemeController.preferenceKey: 'dark',
        });

        await tester.pumpWidget(
          UserDashboardPreviewApp(clock: () => DateTime(2026, 11, 30, 10, 0)),
        );
        await tester.pumpAndSettle();

        var materialApp = tester.widget<MaterialApp>(find.byType(MaterialApp));
        expect(materialApp.themeMode, ThemeMode.dark);
        expect(
          materialApp.theme?.colorScheme.primary,
          UserTheme.light.colorScheme.primary,
        );
        expect(
          materialApp.darkTheme?.colorScheme.primary,
          UserTheme.dark.colorScheme.primary,
        );

        var context = tester.element(find.text('Portfolio Overview'));
        expect(Theme.of(context).brightness, Brightness.dark);

        await tester.tap(find.byTooltip('Switch to light theme'));
        await tester.pumpAndSettle();

        context = tester.element(find.text('Portfolio Overview'));
        expect(Theme.of(context).brightness, Brightness.light);
        materialApp = tester.widget<MaterialApp>(find.byType(MaterialApp));
        expect(materialApp.themeMode, ThemeMode.light);
      },
    );

    testWidgets(
      'supports activity filters, notification bell, holdings & funds route, and responsive nav',
      (WidgetTester tester) async {
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        tester.view.devicePixelRatio = 1.0;

        final themeController = ThemeController(initialMode: ThemeMode.light);
        addTearDown(themeController.dispose);

        Widget buildPreview() => UserDashboardPreviewApp(
          themeController: themeController,
          clock: () => DateTime(2026, 11, 30, 10, 0),
        );

        // Mobile (< 600px)
        tester.view.physicalSize = const Size(390, 844);
        await tester.pumpWidget(buildPreview());
        await tester.pumpAndSettle();
        expect(find.byType(AppBottomNav), findsOneWidget);
        final layoutError = tester.takeException();
        expect(layoutError?.toStringDeep(), isNull);

        // Tablet (600 - 1023px)
        tester.view.physicalSize = const Size(800, 900);
        await tester.pumpWidget(buildPreview());
        await tester.pumpAndSettle();
        expect(find.byType(AppNavigationRailNav), findsOneWidget);
        expect(tester.takeException(), isNull);
        expect(tester.takeException(), isNull);

        // Desktop (>= 1024px)
        tester.view.physicalSize = const Size(1280, 900);
        await tester.pumpWidget(buildPreview());
        await tester.pumpAndSettle();
        expect(find.byType(AppSidebarNav), findsOneWidget);
        expect(find.text('Preview Mode (Unauthenticated)'), findsNothing);
        expect(tester.takeException(), isNull);

        // Notification Bell opens NotificationsScreen
        await tester.tap(find.byTooltip('Notifications'));
        await tester.pumpAndSettle();
        expect(find.text('Notifications'), findsOneWidget);
        expect(find.text('New Bull Call Spread Published'), findsOneWidget);
        await tester.pageBack();
        await tester.pumpAndSettle();

        // Activity filter chip interaction
        final recentActivityFinder = find.byType(RecentActivitySection);
        final dividendChip = find.byWidgetPredicate(
          (w) =>
              w is Semantics &&
              w.properties.label == 'Filter activity by Dividend',
        );
        await tester.ensureVisible(dividendChip);
        await tester.tap(dividendChip);
        await tester.pumpAndSettle();
        expect(
          find.descendant(
            of: recentActivityFinder,
            matching: find.text('ITC Ltd.'),
          ),
          findsOneWidget,
        );
        expect(
          find.descendant(
            of: recentActivityFinder,
            matching: find.text('Tata Consultancy Services Ltd.'),
          ),
          findsNothing,
        );

        // Holdings & Funds opens performance & asset allocation
        await tester.ensureVisible(find.text('Holdings & Funds'));
        await tester.tap(find.text('Holdings & Funds'));
        await tester.pumpAndSettle();
        final allTimeframe = find.descendant(
          of: find.byType(PortfolioPerformanceSection),
          matching: find.text(PerformanceTimeframe.all.label),
        );
        await tester.ensureVisible(allTimeframe);
        await tester.tap(allTimeframe);
        await tester.pumpAndSettle();
        expect(find.text('+₹1,65,000.00 (+15.00%)'), findsOneWidget);
        final domesticEquitiesRow = find.descendant(
          of: find.byType(AssetAllocationSection),
          matching: find.text('Domestic Equities'),
        );
        await tester.ensureVisible(domesticEquitiesRow);
        await tester.tap(domesticEquitiesRow);
        await tester.pumpAndSettle();
        expect(find.text('₹5.57L'), findsOneWidget);
        await tester.pageBack();
        await tester.pumpAndSettle();

        // Navigation switching
        await tester.tap(find.text('Watchlist'));
        await tester.pumpAndSettle();
        expect(find.text('Infosys Ltd.'), findsOneWidget);
      },
    );

    testWidgets(
      'production UserApp remains protected by AuthGate and does not show preview indicator',
      (WidgetTester tester) async {
        SharedPreferences.setMockInitialValues(<String, Object>{});
        final unauth = FakeAuthService();

        await tester.pumpWidget(
          UserApp(bootstrap: bootstrapWithAuthService(AppFlavor.user, unauth)),
        );
        await tester.pumpAndSettle();

        expect(find.text('Sign in to your account'), findsOneWidget);
        expect(find.text('Portfolio Overview'), findsNothing);
        expect(find.text('DEMO PREVIEW — NOT AUTHENTICATED'), findsNothing);
      },
    );
  });
}
