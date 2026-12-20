import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:material_ui/material_ui.dart';

import 'package:wise_investor/apps/user/account/data/broker_repository.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/apps/user/dashboard/data/mock_user_dashboard_repository.dart';
import 'package:wise_investor/apps/user/dashboard/widgets/dashboard_header.dart';
import 'package:wise_investor/apps/user/dashboard/widgets/user_dashboard_scaffold.dart';
import 'package:wise_investor/apps/user/markets/data/market_repository.dart';
import 'package:wise_investor/apps/user/notifications/data/notification_repository.dart';
import 'package:wise_investor/apps/user/portfolio/data/broker_portfolio_repository.dart';
import 'package:wise_investor/apps/user/recommendations/data/recommendation_repository.dart';
import 'package:wise_investor/apps/user/recommendations/data/suggestion_decision_repository.dart';
import 'package:wise_investor/apps/user/shared/broker_boundary.dart';
import 'package:wise_investor/apps/user/trading/data/order_repository.dart';
import 'package:wise_investor/apps/user/watchlist/data/watchlist_repository.dart';
import 'package:wise_investor/shared/themes/theme_controller.dart';
import 'package:wise_investor/shared/themes/theme_scope.dart';
import 'package:wise_investor/shared/components/navigation/app_bottom_nav.dart';
import 'package:wise_investor/shared/components/navigation/app_sidebar_nav.dart';
import 'package:wise_investor/shared/components/navigation/app_navigation_rail.dart';

/// Visual capture harness for the six main User App workspaces.
///
/// This renders the real [UserDashboardScaffold] with the app's deterministic
/// demo repositories, at exact desktop/mobile viewports, in dark and light
/// themes, and writes PNGs of the actual Flutter render tree.
///
/// Run with:
///   $env:CAPTURE_SCREENSHOTS='true'
///   flutter test test\visual\visual_capture_test.dart
void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  final captureEnabled = Platform.environment['CAPTURE_SCREENSHOTS'] == 'true';

  setUp(() => SharedPreferences.setMockInitialValues({}));
  setUpAll(() async {
    if (captureEnabled) {
      await _loadFonts();
    }
  });

  const pages = <String>[
    'Dashboard',
    'Recommendations',
    'Market',
    'Watchlist',
    'My Trades',
    'Account',
  ];

  const viewports = <String, ({double width, double height, bool mobile})>{
    'desktop': (width: 1440, height: 900, mobile: false),
    'tablet': (width: 768, height: 1024, mobile: false),
    'mobile': (width: 390, height: 844, mobile: true),
  };

  const themes = <String, ThemeMode>{
    'dark': ThemeMode.dark,
    'light': ThemeMode.light,
  };

  for (final viewport in viewports.entries) {
    for (final page in pages) {
      for (final theme in themes.entries) {
        testWidgets(
          'capture ${viewport.key} ${theme.key} $page',
          (tester) async {
            final repos = _DemoRepos();
            addTearDown(repos.dispose);
            final boundaryKey = GlobalKey();
            final controller = ThemeController(initialMode: theme.value);
            addTearDown(controller.dispose);

            await _pumpScaffold(
              tester,
              repos: repos,
              controller: controller,
              boundaryKey: boundaryKey,
              width: viewport.value.width,
              height: viewport.value.height,
              mobile: viewport.value.mobile,
            );

            await _goTo(
              tester,
              page,
              mobile: viewport.value.mobile,
              tablet: viewport.key == 'tablet',
            );

            await _capture(
              tester,
              boundaryKey,
              path:
                  '$_screenshotRoot/${theme.key}/${viewport.key}-${_fileStem(page)}.png',
              pixelRatio: viewport.value.mobile ? 2.0 : 1.0,
            );

            expect(find.text('Investment Dashboard'), findsNothing);
            if (page == 'Dashboard') {
              final activity = find.text('Recent Activity');
              await tester.ensureVisible(activity);
              await tester.pumpAndSettle();
              await _capture(
                tester,
                boundaryKey,
                path: '$_screenshotRoot/${theme.key}/${viewport.key}-dashboard-recent-activity.png',
                pixelRatio: viewport.value.mobile ? 2.0 : 1.0,
              );
            }
            if (page == 'Recommendations') {
              expect(find.text('Researcher Suggestions'), findsNothing);
              expect(find.text('DEMO SUGGESTIONS — NOT LIVE ADVISORY'), findsNothing);
              final details = find.text('View Details');
              expect(details, findsWidgets);
              if (details.evaluate().length >= 2) {
                final first = tester.getTopLeft(details.at(0));
                final second = tester.getTopLeft(details.at(1));
                if (viewport.value.mobile) {
                  expect(second.dy, greaterThan(first.dy));
                } else {
                  expect(second.dy, closeTo(first.dy, 0.5));
                  expect(second.dx, greaterThan(first.dx));
                }
              }
            }
            if (page == 'My Trades') {
              final execution = find.byType(ExpansionTile).first;
              expect(execution, findsOneWidget);
              await tester.tap(execution);
              await tester.pumpAndSettle();
              await _capture(
                tester,
                boundaryKey,
                path: '$_screenshotRoot/${theme.key}/${viewport.key}-my-trades-expanded.png',
                pixelRatio: viewport.value.mobile ? 2.0 : 1.0,
              );
            }
            if (page == 'Account') {
              final preferences = find.text('Notification Settings');
              await tester.ensureVisible(preferences);
              await tester.pumpAndSettle();
              await _capture(
                tester,
                boundaryKey,
                path: '$_screenshotRoot/${theme.key}/${viewport.key}-account-notifications.png',
                pixelRatio: viewport.value.mobile ? 2.0 : 1.0,
              );
              final security = find.text('Security & Session');
              await tester.ensureVisible(security);
              await tester.pumpAndSettle();
              await _capture(
                tester,
                boundaryKey,
                path: '$_screenshotRoot/${theme.key}/${viewport.key}-account-security-session.png',
                pixelRatio: viewport.value.mobile ? 2.0 : 1.0,
              );
            }
          },
          skip: !captureEnabled,
        );
      }
    }
  }
}

final String _screenshotRoot =
    Platform.environment['WI_SCREENSHOT_DIR'] ?? 'screenshots';

String _fileStem(String page) => page.toLowerCase().replaceAll(' ', '-');

Future<void> _loadFonts() async {
  final inter = FontLoader('Inter');
  var loadedAny = false;
  for (final path in <String>[
    r'C:\Windows\Fonts\segoeui.ttf',
    r'C:\Windows\Fonts\segoeuib.ttf',
    r'C:\Windows\Fonts\segoeuisl.ttf',
    r'C:\Windows\Fonts\segoeuil.ttf',
    r'C:\Windows\Fonts\seguisb.ttf',
  ]) {
    final file = File(path);
    if (!file.existsSync()) {
      continue;
    }
    loadedAny = true;
    inter.addFont(Future.value(ByteData.sublistView(file.readAsBytesSync())));
  }
  if (loadedAny) {
    await inter.load();
  }

  final root = Platform.environment['FLUTTER_ROOT'];
  if (root == null) return;
  final iconFile = File(
    '$root/bin/cache/artifacts/material_fonts/MaterialIcons-Regular.otf',
  );
  if (iconFile.existsSync()) {
    final icons = FontLoader('MaterialIcons')
      ..addFont(
        Future.value(ByteData.sublistView(iconFile.readAsBytesSync())),
      );
    await icons.load();
  }
}

Future<void> _pumpScaffold(
  WidgetTester tester, {
  required _DemoRepos repos,
  required ThemeController controller,
  required GlobalKey boundaryKey,
  required double width,
  required double height,
  required bool mobile,
}) async {
  final dpr = mobile ? 2.0 : 1.0;
  tester.view.physicalSize = Size(width * dpr, height * dpr);
  tester.view.devicePixelRatio = dpr;
  addTearDown(tester.view.reset);

  await tester.pumpWidget(
    _CaptureApp(
      repos: repos,
      controller: controller,
      boundaryKey: boundaryKey,
    ),
  );
  await tester.pumpAndSettle();
}

class _CaptureApp extends StatelessWidget {
  const _CaptureApp({
    required this.repos,
    required this.controller,
    required this.boundaryKey,
  });

  final _DemoRepos repos;
  final ThemeController controller;
  final GlobalKey boundaryKey;

  @override
  Widget build(BuildContext context) {
    return RepaintBoundary(
      key: boundaryKey,
      child: ThemeScope(
        controller: controller,
        child: ListenableBuilder(
          listenable: controller,
          builder: (context, _) {
            return MaterialApp(
              title: 'WiseInvestor',
              debugShowCheckedModeBanner: false,
              theme: UserTheme.light,
              darkTheme: UserTheme.dark,
              themeMode: controller.themeMode,
              home: UserDashboardScaffold(
                profile: _demoProfile,
                environmentLabel: 'production',
                repository: const MockUserDashboardRepository(),
                marketRepository: repos.market,
                watchlistRepository: repos.watchlist,
                orderRepository: repos.orders,
                recommendationRepository: repos.recommendations,
                decisionRepository: repos.decisions,
                notificationRepository: repos.notifications,
                brokerGateway: const SimulatedBrokerGateway(),
                brokerRepository: repos.brokers,
                portfolioRepository: repos.portfolio,
                clock: _fixedClock,
              ),
            );
          },
        ),
      ),
    );
  }
}

const UserDisplayProfile _demoProfile = UserDisplayProfile(
  displayName: 'Aarav Mehta',
  email: 'aarav.mehta@wiseinvestor.in',
  initials: 'AM',
);

DateTime _fixedClock() => DateTime(2026, 12, 5, 10, 0);

class _DemoRepos {
  final MockBrokerRepository brokers = MockBrokerRepository(clock: _fixedClock);
  final MockBrokerPortfolioRepository portfolio = MockBrokerPortfolioRepository(
    clock: _fixedClock,
  );
  final MockMarketRepository market = const MockMarketRepository();
  final LocalWatchlistRepository watchlist = LocalWatchlistRepository(
    initialSymbols: LocalWatchlistRepository.defaultDemoSymbols,
    enablePersistence: false,
    clock: _fixedClock,
  );
  final MockOrderRepository orders = MockOrderRepository(clock: _fixedClock);
  final MockRecommendationRepository recommendations =
      const MockRecommendationRepository();
  final LocalSuggestionDecisionRepository decisions =
      LocalSuggestionDecisionRepository(
        persistToStorage: false,
        clock: _fixedClock,
      );
  final MockNotificationRepository notifications = MockNotificationRepository(
    clock: _fixedClock,
  );

  void dispose() {
    brokers.dispose();
    watchlist.dispose();
    orders.dispose();
    decisions.dispose();
    notifications.dispose();
  }
}

Future<void> _goTo(
  WidgetTester tester,
  String page, {
  required bool mobile,
  required bool tablet,
}) async {
  if (page == 'Dashboard') {
    return;
  }

  if (page == 'Account') {
    await tester.tap(find.byTooltip('Account menu'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Account Settings'));
    await tester.pumpAndSettle();
    return;
  }

  const primaryOnMobile = <String>{'Recommendations', 'Market', 'My Trades'};

  if (mobile) {
    if (!primaryOnMobile.contains(page)) {
      await tester.tap(
        find.descendant(
          of: find.byType(AppBottomNav),
          matching: find.text('More'),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text(page).last);
    } else {
      await tester.tap(
        find.descendant(
          of: find.byType(AppBottomNav),
          matching: find.text(page),
        ),
      );
    }
  } else if (tablet) {
    await tester.tap(
      find.descendant(
        of: find.byType(AppNavigationRailNav),
        matching: find.text(page),
      ),
    );
  } else {
    await tester.tap(
      find.descendant(
        of: find.byType(AppSidebarNav),
        matching: find.text(page),
      ),
    );
  }
  await tester.pumpAndSettle();
}

Future<void> _capture(
  WidgetTester tester,
  GlobalKey boundaryKey, {
  required String path,
  required double pixelRatio,
}) async {
  final boundary =
      boundaryKey.currentContext!.findRenderObject()! as RenderRepaintBoundary;
  final data = await tester.runAsync(() async {
    final image = await boundary.toImage(pixelRatio: pixelRatio);
    final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
    image.dispose();
    return bytes;
  });
  final file = File(path);
  file.parent.createSync(recursive: true);
  file.writeAsBytesSync(data!.buffer.asUint8List());
  // ignore: avoid_print
  print('Captured $path');
}
