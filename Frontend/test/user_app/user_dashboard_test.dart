import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/apps/user/dashboard/data/mock_user_dashboard_repository.dart';
import 'package:wise_investor/apps/user/dashboard/models/user_dashboard_models.dart';
import 'package:wise_investor/apps/user/dashboard/utils/inr_formatter.dart';
import 'package:wise_investor/apps/user/dashboard/widgets/asset_allocation_section.dart';
import 'package:wise_investor/apps/user/dashboard/widgets/dashboard_header.dart';
import 'package:wise_investor/apps/user/dashboard/widgets/portfolio_performance_section.dart';
import 'package:wise_investor/apps/user/recommendations/data/recommendation_repository.dart';
import 'package:wise_investor/apps/user/recommendations/widgets/recommendations_preview_section.dart';
import 'package:wise_investor/apps/user/screens/user_home_screen.dart';
import 'package:wise_investor/apps/user/trading/data/order_repository.dart';
import 'package:wise_investor/core/authentication/auth_session.dart';
import 'package:wise_investor/shared/components/components.dart';
import 'package:wise_investor/shared/themes/theme_controller.dart';
import 'package:wise_investor/shared/themes/theme_scope.dart';

import '../support/fake_auth_service.dart';

class _DelayedOrFailingRepository implements UserDashboardRepository {
  _DelayedOrFailingRepository({this.initialSnapshot, required this.onFetch});

  final UserDashboardSnapshot? initialSnapshot;
  final Future<UserDashboardSnapshot> Function() onFetch;

  @override
  UserDashboardSnapshot? getInitialSnapshot() => initialSnapshot;

  @override
  Future<UserDashboardSnapshot> fetchDashboard() => onFetch();
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('InrFormatter', () {
    test('formats positive and negative INR amounts with Indian grouping', () {
      expect(InrFormatter.format(1265000), '₹12,65,000.00');
      expect(InrFormatter.format(1100000), '₹11,00,000.00');
      expect(InrFormatter.format(63250), '₹63,250.00');
      expect(InrFormatter.format(850.5), '₹850.50');
      expect(InrFormatter.format(165000, signed: true), '+₹1,65,000.00');
      expect(InrFormatter.format(-114.5, signed: true), '-₹114.50');
      expect(InrFormatter.format(2948.5, includeSymbol: false), '2,948.50');
    });

    test('formats compact INR chart ticks and dates', () {
      expect(InrFormatter.formatCompact(1265000), '₹12.65L');
      expect(InrFormatter.formatCompact(15000000), '₹1.5Cr');
      expect(InrFormatter.formatCompact(45000), '₹45K');
      expect(InrFormatter.formatPercent(15.0), '+15.00%');
      expect(InrFormatter.formatPercent(-0.48), '-0.48%');
      expect(
        InrFormatter.formatFullDate(DateTime(2026, 11, 30)),
        'Monday, 30 Nov 2026',
      );
    });
  });

  group('MockUserDashboardRepository Consistency', () {
    test('portfolio figures, allocations, and performance series are mathematically consistent', () {
      const repo = MockUserDashboardRepository();
      final snapshot = repo.getInitialSnapshot();

      expect(snapshot.summary.totalInvested, 1100000.00);
      expect(snapshot.summary.currentValue, 1265000.00);
      expect(
        snapshot.summary.profitLoss,
        snapshot.summary.currentValue - snapshot.summary.totalInvested,
      );
      expect(snapshot.summary.profitLoss, 165000.00);
      expect(snapshot.summary.returnPercent, closeTo(15.00, 0.0001));
      expect(snapshot.summary.isProfit, isTrue);

      // Asset allocation totals must equal 100% and current portfolio value
      expect(snapshot.totalAllocationPercent, closeTo(100.0, 0.0001));
      expect(
        snapshot.totalAllocationAmount,
        closeTo(snapshot.summary.currentValue, 0.01),
      );

      // Every timeframe series must end at current portfolio value
      for (final timeframe in PerformanceTimeframe.values) {
        final series = snapshot.seriesFor(timeframe);
        expect(series.points.length, greaterThanOrEqualTo(2));
        expect(series.endValue, snapshot.summary.currentValue);
      }

      // ALL series starts at total invested and matches cumulative profit/loss
      final allSeries = snapshot.seriesFor(PerformanceTimeframe.all);
      expect(allSeries.startValue, snapshot.summary.totalInvested);
      expect(allSeries.changeAmount, snapshot.summary.profitLoss);
      expect(
        allSeries.changePercent,
        closeTo(snapshot.summary.returnPercent, 0.0001),
      );
    });
  });

  group('UserDisplayProfile Greeting Resolution', () {
    test('uses available user fields without inventing missing data', () {
      final named = UserDisplayProfile.fromSession(
        FakeAuthService.authenticatedSession(),
      );
      expect(named.displayName, 'Test User');
      expect(named.initials, 'TU');
      expect(
        named.greetingHeadline(DateTime(2026, 11, 30, 9)),
        'Good morning, Test User',
      );

      final emailOnly = UserDisplayProfile.fromSession(
        const AuthSession(
          status: AuthStatus.authenticated,
          accessToken: 'a',
          refreshToken: 'r',
          user: <String, dynamic>{'email': 'investor@example.com'},
        ),
      );
      expect(emailOnly.displayName, isNull);
      expect(emailOnly.email, 'investor@example.com');
      expect(
        emailOnly.greetingHeadline(DateTime(2026, 11, 30, 14)),
        'Good afternoon, investor@example.com',
      );

      final empty = UserDisplayProfile.fromSession(null);
      expect(empty.displayName, isNull);
      expect(empty.email, isNull);
      expect(
        empty.greetingHeadline(DateTime(2026, 11, 30, 20)),
        'Good evening',
      );
    });
  });

  group('UserHomeScreen Dashboard Widgets & Interactions', () {
    testWidgets(
      'renders the dashboard without Market or Watchlist and keeps the demo disclosure',
      (WidgetTester tester) async {
        final auth = FakeAuthService(
          initialSession: FakeAuthService.authenticatedSession(),
        );

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: UserHomeScreen(
              environmentLabel: 'development',
              authService: auth,
              repository: const MockUserDashboardRepository(),
              clock: () => DateTime(2026, 11, 30, 10, 0),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(
          find.byKey(const ValueKey('portfolio-balance-band')),
          findsOneWidget,
        );
        expect(
          tester.getTopLeft(find.text('Portfolio Overview')).dy,
          lessThan(tester.getTopLeft(find.text('Latest Recommendations')).dy),
        );

        // A. Dashboard opens directly on the portfolio workspace.
        expect(find.text('Investment Dashboard'), findsNothing);
        expect(find.text('Good morning, Test User'), findsNothing);
        expect(find.textContaining('Monday, 30 Nov 2026'), findsNothing);

        // 1. Portfolio Overview
        expect(find.text('Portfolio Overview'), findsOneWidget);
        expect(find.text('AVAILABLE FUNDS'), findsOneWidget);
        expect(
          tester
              .widget<Text>(
                find.byKey(const ValueKey('portfolio-available-funds-value')),
              )
              .data,
          '\u20b92,45,000.00',
        );
        expect(find.text('₹12,65,000.00'), findsWidgets);
        expect(find.text('Current Portfolio Value'), findsOneWidget);
        expect(find.text('₹2,45,000.00'), findsOneWidget);
        expect(find.text("Today's P&L"), findsOneWidget);
        expect(find.text('+₹8,450.00'), findsOneWidget);
        expect(find.text('Overall P&L'), findsOneWidget);
        expect(find.text('+₹1,65,000.00'), findsOneWidget);

        // 2. Latest Recommendations
        expect(find.text('Latest Recommendations'), findsOneWidget);

        // 3. Active Executions
        expect(find.text('Active Executions'), findsOneWidget);

        // 4. My Positions
        expect(find.text('My Positions'), findsOneWidget);
        expect(find.text('RELIANCE'), findsWidgets);

        expect(find.text('Market Snapshot & Watchlist'), findsNothing);
        expect(find.text('Market'), findsNothing);
        expect(find.text('Watchlist'), findsNothing);
        expect(find.textContaining('not live market data'), findsOneWidget);

        // 6. Recent Activity
        expect(find.text('Recent Activity'), findsOneWidget);
        expect(find.text('Nippon India ETF Nifty 50 BeES'), findsOneWidget);
      },
    );

    testWidgets(
      'Holdings & Funds screen shows chart periods and asset allocation donut interactions',
      (WidgetTester tester) async {
        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: UserHomeScreen(
              environmentLabel: 'development',
              repository: const MockUserDashboardRepository(),
              clock: () => DateTime(2026, 11, 30, 10, 0),
            ),
          ),
        );
        await tester.pumpAndSettle();

        await tester.tap(find.text('Holdings & Funds'));
        await tester.pumpAndSettle();

        // Portfolio Performance: Default is 1M (+₹46,500.00 (+3.82%))
        expect(find.text('Portfolio Performance'), findsOneWidget);
        expect(find.text('+₹46,500.00 (+3.82%)'), findsOneWidget);

        final perf1w = find.descendant(
          of: find.byType(PortfolioPerformanceSection),
          matching: find.text('1W'),
        );
        await tester.ensureVisible(perf1w);
        await tester.tap(perf1w);
        await tester.pumpAndSettle();
        expect(find.text('+₹16,800.00 (+1.35%)'), findsOneWidget);

        final perfAll = find.descendant(
          of: find.byType(PortfolioPerformanceSection),
          matching: find.text('ALL'),
        );
        await tester.ensureVisible(perfAll);
        await tester.tap(perfAll);
        await tester.pumpAndSettle();
        expect(find.text('+₹1,65,000.00 (+15.00%)'), findsOneWidget);

        // Asset Allocation: tapping row updates center donut readout
        expect(find.text('Total Allocated'), findsOneWidget);
        final fixedIncomeRow = find.descendant(
          of: find.byType(AssetAllocationSection),
          matching: find.text('Fixed Income & Bonds'),
        );
        await tester.ensureVisible(fixedIncomeRow);
        await tester.tap(fixedIncomeRow);
        await tester.pumpAndSettle();
        expect(find.text('Total Allocated'), findsNothing);
        expect(find.text('₹2.02L'), findsOneWidget);
      },
    );

    testWidgets(
      'activity filter chips filter rows and show empty state when needed',
      (WidgetTester tester) async {
        final baseSnapshot =
            MockUserDashboardRepository.buildDeterministicSnapshot();
        // Remove Sell items to verify empty filtered state
        final noSellSnapshot = baseSnapshot.copyWith(
          recentActivity: baseSnapshot.recentActivity
              .where((a) => a.type != ActivityType.sell)
              .toList(growable: false),
        );

        final repo = _DelayedOrFailingRepository(
          initialSnapshot: noSellSnapshot,
          onFetch: () async => noSellSnapshot,
        );

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: UserHomeScreen(
              environmentLabel: 'development',
              repository: repo,
              clock: () => DateTime(2026, 11, 30, 10, 0),
            ),
          ),
        );
        await tester.pumpAndSettle();

        final sellChip = find.byWidgetPredicate(
          (widget) =>
              widget is Semantics &&
              widget.properties.label == 'Filter activity by Sell',
        );
        await tester.ensureVisible(sellChip);
        await tester.tap(sellChip);
        await tester.pumpAndSettle();

        expect(find.text('No Sell Transactions'), findsOneWidget);
        expect(find.text('Show all activity'), findsOneWidget);

        await tester.tap(find.text('Show all activity'));
        await tester.pumpAndSettle();

        expect(find.text('No Sell Transactions'), findsNothing);
        expect(find.text('ITC Ltd.'), findsOneWidget);
      },
    );

    testWidgets('handles initial loading, error state, and retry recovery', (
      WidgetTester tester,
    ) async {
      tester.view.devicePixelRatio = 1;
      tester.view.physicalSize = const Size(1280, 900);
      addTearDown(tester.view.resetDevicePixelRatio);
      addTearDown(tester.view.resetPhysicalSize);
      var shouldFail = true;
      final completer = Completer<UserDashboardSnapshot>();
      final repo = _DelayedOrFailingRepository(
        initialSnapshot: null,
        onFetch: () async {
          if (shouldFail) {
            return completer.future;
          }
          return MockUserDashboardRepository.buildDeterministicSnapshot();
        },
      );

      await tester.pumpWidget(
        MaterialApp(
          theme: UserTheme.light,
          home: UserHomeScreen(
            environmentLabel: 'development',
            repository: repo,
          ),
        ),
      );
      await tester.pump();

      expect(find.text('Loading investment dashboard...'), findsOneWidget);

      completer.completeError(Exception('Network error'));
      await tester.pumpAndSettle();

      expect(find.text('Unable to Load Dashboard'), findsOneWidget);
      expect(find.text('Retry'), findsOneWidget);

      await tester.tap(find.text('Strategies'));
      await tester.pumpAndSettle();
      expect(
        find.byKey(const Key('investor-strategies-heading')),
        findsOneWidget,
      );
      expect(find.text('Unable to Load Dashboard'), findsNothing);

      await tester.tap(find.text('Dashboard'));
      await tester.pumpAndSettle();
      expect(find.text('Unable to Load Dashboard'), findsOneWidget);

      shouldFail = false;
      await tester.tap(find.text('Retry'));
      await tester.pumpAndSettle();

      expect(find.text('Portfolio Overview'), findsOneWidget);
    });

    testWidgets(
      'responsive layout switches between mobile, tablet, and desktop nav without overflow',
      (WidgetTester tester) async {
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        tester.view.devicePixelRatio = 1.0;

        final orderRepo = MockOrderRepository(
          clock: () => DateTime(2026, 11, 30, 10, 0),
        );
        addTearDown(orderRepo.dispose);

        Widget buildApp() => MaterialApp(
          theme: UserTheme.light,
          home: UserHomeScreen(
            environmentLabel: 'development',
            authService: FakeAuthService(
              initialSession: FakeAuthService.authenticatedSession(),
            ),
            repository: const MockUserDashboardRepository(),
            orderRepository: orderRepo,
            clock: () => DateTime(2026, 11, 30, 10, 0),
          ),
        );

        // Mobile (< 600px)
        tester.view.physicalSize = const Size(390, 844);
        await tester.pumpWidget(buildApp());
        await tester.pumpAndSettle();
        expect(find.byType(AppBottomNav), findsOneWidget);
        expect(find.byType(AppNavigationRailNav), findsNothing);
        expect(find.byType(AppSidebarNav), findsNothing);
        expect(tester.takeException(), isNull);

        await tester.tap(find.text('More'));
        await tester.pumpAndSettle();
        final mobileSubscription = tester.getRect(find.text('Subscription'));
        final mobileHelpSupport = tester.getRect(find.text('Help & Support'));
        expect(mobileSubscription.top, lessThan(mobileHelpSupport.top));
        await tester.tap(find.text('Subscription'));
        await tester.pumpAndSettle();
        expect(find.text('Subscription plans'), findsOneWidget);

        await tester.tap(find.text('More'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Help & Support'));
        await tester.pumpAndSettle();
        expect(find.text('Platform Model'), findsOneWidget);
        expect(find.text('Information Hub'), findsOneWidget);
        expect(find.text('FAQs'), findsOneWidget);

        // Tablet (600 - 1023px)
        tester.view.physicalSize = const Size(800, 900);
        await tester.pumpWidget(buildApp());
        await tester.pumpAndSettle();
        expect(find.byType(AppNavigationRailNav), findsOneWidget);
        expect(find.byType(AppBottomNav), findsNothing);
        expect(find.byType(AppSidebarNav), findsNothing);
        expect(tester.takeException(), isNull);
        final tabletSubscription = find.descendant(
          of: find.byType(AppNavigationRailNav),
          matching: find.text('Subscription'),
        );
        final tabletHelpSupport = find.descendant(
          of: find.byType(AppNavigationRailNav),
          matching: find.text('Help & Support'),
        );
        expect(
          tester.getRect(tabletSubscription).top,
          lessThan(tester.getRect(tabletHelpSupport).top),
        );
        await tester.tap(tabletSubscription);
        await tester.pumpAndSettle();
        expect(find.text('Subscription plans'), findsOneWidget);
        await tester.tap(tabletHelpSupport);
        await tester.pumpAndSettle();
        expect(find.text('Platform Model'), findsOneWidget);

        // Desktop (>= 1024px)
        tester.view.physicalSize = const Size(1280, 900);
        await tester.pumpWidget(buildApp());
        await tester.pumpAndSettle();
        expect(find.byType(AppSidebarNav), findsOneWidget);
        expect(find.byType(AppBottomNav), findsNothing);
        expect(find.byType(AppNavigationRailNav), findsNothing);
        expect(tester.takeException(), isNull);
        expect(find.text("Test User's Workspace"), findsOneWidget);
        expect(find.text('Investment Workspace'), findsNothing);
        final desktopSubscription = find.descendant(
          of: find.byType(AppSidebarNav),
          matching: find.text('Subscription'),
        );
        final desktopHelpSupport = find.descendant(
          of: find.byType(AppSidebarNav),
          matching: find.text('Help & Support'),
        );
        expect(
          tester.getRect(desktopSubscription).top,
          lessThan(tester.getRect(desktopHelpSupport).top),
        );
        await tester.tap(desktopSubscription);
        await tester.pumpAndSettle();
        expect(find.text('Subscription plans'), findsOneWidget);
        await tester.tap(desktopHelpSupport);
        await tester.pumpAndSettle();
        expect(find.text('Platform Model'), findsOneWidget);

        // Notification Bell in top-right header
        expect(find.byTooltip('Notifications'), findsOneWidget);

        // Switch tabs in desktop sidebar
        await tester.tap(
          find.descendant(
            of: find.byType(AppSidebarNav),
            matching: find.text('Recommendations'),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('Recommendations (0)'), findsOneWidget);

        await tester.tap(
          find.descendant(
            of: find.byType(AppSidebarNav),
            matching: find.text('My Trades'),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('Parag Parikh Flexi Cap Fund'), findsNothing);
        expect(find.text('Recommendation Executions (1)'), findsOneWidget);
      },
    );

    testWidgets('supports dark theme and ThemeScope switching', (
      WidgetTester tester,
    ) async {
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      tester.view.devicePixelRatio = 1;
      tester.view.physicalSize = const Size(1280, 900);
      final controller = ThemeController(initialMode: ThemeMode.dark);
      addTearDown(controller.dispose);

      await tester.pumpWidget(
        ThemeScope(
          controller: controller,
          child: ListenableBuilder(
            listenable: controller,
            builder: (context, _) {
              return MaterialApp(
                theme: UserTheme.light,
                darkTheme: UserTheme.dark,
                themeMode: controller.themeMode,
                home: UserHomeScreen(
                  environmentLabel: 'development',
                  clock: () => DateTime(2026, 11, 30, 10, 0),
                ),
              );
            },
          ),
        ),
      );
      await tester.pumpAndSettle();

      var context = tester.element(find.text('Portfolio Overview'));
      expect(Theme.of(context).brightness, Brightness.dark);

      expect(find.text('Workspace'), findsOneWidget);
      expect(find.text('Theme'), findsNothing);
      final toggleButton = find.byTooltip('Switch to light theme');
      expect(toggleButton, findsOneWidget);
      expect(find.byTooltip('Refresh dashboard data'), findsOneWidget);
      await tester.tap(toggleButton);
      await tester.pumpAndSettle();

      context = tester.element(find.text('Portfolio Overview'));
      expect(Theme.of(context).brightness, Brightness.light);

      tester.view.physicalSize = const Size(360, 780);
      await tester.pumpAndSettle();
      expect(find.byTooltip('Switch to dark theme'), findsOneWidget);
      await tester.tap(find.byTooltip('Open navigation menu'));
      await tester.pumpAndSettle();
      expect(find.text('Workspace'), findsOneWidget);
      expect(find.text('Theme'), findsNothing);
      expect(tester.takeException(), isNull);
    });

    testWidgets('chart tap inspection and empty activity state work cleanly', (
      WidgetTester tester,
    ) async {
      final base = MockUserDashboardRepository.buildDeterministicSnapshot();
      final emptyActivitySnapshot = base.copyWith(recentActivity: const []);
      final repo = _DelayedOrFailingRepository(
        initialSnapshot: emptyActivitySnapshot,
        onFetch: () async => emptyActivitySnapshot,
      );

      await tester.pumpWidget(
        MaterialApp(
          theme: UserTheme.light,
          home: UserHomeScreen(
            environmentLabel: 'development',
            repository: repo,
            clock: () => DateTime(2026, 11, 30, 10, 0),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('No Recent Activity'), findsOneWidget);

      await tester.tap(find.text('Holdings & Funds'));
      await tester.pumpAndSettle();

      // Tap near left side of performance chart to inspect an earlier point
      final chartFinder = find.byWidgetPredicate(
        (w) =>
            w is Semantics &&
            (w.properties.label?.startsWith('Portfolio performance chart') ??
                false),
      );
      expect(chartFinder, findsOneWidget);
      await tester.ensureVisible(chartFinder);
      await tester.pumpAndSettle();
      final chartBox = tester.getRect(chartFinder);
      await tester.tapAt(Offset(chartBox.left + 64, chartBox.center.dy));
      await tester.pumpAndSettle();

      expect(find.textContaining('Point Valuation'), findsOneWidget);
    });

    testWidgets('narrow 360px mobile renders all tabs with zero overflow', (
      WidgetTester tester,
    ) async {
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      tester.view.devicePixelRatio = 1.0;
      tester.view.physicalSize = const Size(360, 780);

      final orderRepo = MockOrderRepository(
        clock: () => DateTime(2026, 11, 30, 10, 0),
      );
      addTearDown(orderRepo.dispose);

      await tester.pumpWidget(
        MaterialApp(
          theme: UserTheme.light,
          home: UserHomeScreen(
            environmentLabel: 'development',
            authService: FakeAuthService(
              initialSession: FakeAuthService.authenticatedSession(),
            ),
            repository: const MockUserDashboardRepository(),
            orderRepository: orderRepo,
            clock: () => DateTime(2026, 11, 30, 10, 0),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);

      await tester.tap(
        find.descendant(
          of: find.byType(AppBottomNav),
          matching: find.byIcon(Icons.lightbulb_outline_rounded),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Recommendations (0)'), findsOneWidget);
      expect(tester.takeException(), isNull);

      await tester.tap(
        find.descendant(
          of: find.byType(AppBottomNav),
          matching: find.byIcon(Icons.receipt_long_outlined),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Recommendation Executions (1)'), findsOneWidget);
      expect(tester.takeException(), isNull);

      await tester.tap(find.text('More'));
      await tester.pumpAndSettle();
      expect(find.text('Watchlist'), findsNothing);
      expect(
        find.descendant(
          of: find.byType(AppBottomNav),
          matching: find.text('Market'),
        ),
        findsNothing,
      );
      await tester.tap(find.text('Help & Support'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Strategies'));
      await tester.pumpAndSettle();
      expect(
        find.byKey(const Key('investor-strategies-heading')),
        findsOneWidget,
      );

      await tester.tap(find.byTooltip('Account menu'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Account Settings'));
      await tester.pumpAndSettle();
      expect(find.text('Account & Settings'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });

    testWidgets(
      'RecommendationsPreviewSection shows 2 cards per row on desktop/tablet and 1 per row on mobile',
      (WidgetTester tester) async {
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        tester.view.devicePixelRatio = 1.0;

        const recRepo = MockRecommendationRepository();

        Widget buildDashboard() => MaterialApp(
          theme: UserTheme.light,
          home: UserHomeScreen(
            environmentLabel: 'development',
            authService: FakeAuthService(
              initialSession: FakeAuthService.authenticatedSession(),
            ),
            repository: const MockUserDashboardRepository(),
            recommendationRepository: recRepo,
            clock: () => DateTime(2026, 11, 30, 10, 0),
          ),
        );

        final firstTitle = find.text('Large-Cap Energy & Retail Momentum Idea');
        final secondTitle = find.text('NIFTY Bull Call Spread Strategy');
        final thirdTitle = find.text('IT Services Swing Accumulation');

        // 1. Desktop (1440px): 2 cards per row inside RecommendationsPreviewSection
        tester.view.physicalSize = const Size(1440, 900);
        await tester.pumpWidget(buildDashboard());
        await tester.pumpAndSettle();
        expect(find.byType(RecommendationsPreviewSection), findsOneWidget);
        expect(
          tester.getTopLeft(firstTitle).dy,
          closeTo(tester.getTopLeft(secondTitle).dy, 2.0),
        );
        expect(
          tester.getTopLeft(thirdTitle).dy,
          greaterThan(tester.getTopLeft(firstTitle).dy),
        );
        expect(tester.takeException(), isNull);

        // 2. Tablet (768px): 2 cards per row
        tester.view.physicalSize = const Size(768, 900);
        await tester.pumpWidget(buildDashboard());
        await tester.pumpAndSettle();
        await tester.ensureVisible(firstTitle);
        expect(
          tester.getTopLeft(firstTitle).dy,
          closeTo(tester.getTopLeft(secondTitle).dy, 2.0),
        );
        expect(
          tester.getTopLeft(thirdTitle).dy,
          greaterThan(tester.getTopLeft(firstTitle).dy),
        );
        expect(tester.takeException(), isNull);

        // 3. Mobile (360px): 1 card per row
        tester.view.physicalSize = const Size(360, 780);
        await tester.pumpWidget(buildDashboard());
        await tester.pumpAndSettle();
        await tester.ensureVisible(firstTitle);
        expect(
          tester.getTopLeft(secondTitle).dy,
          greaterThan(tester.getTopLeft(firstTitle).dy),
        );
        expect(tester.takeException(), isNull);
      },
    );
  });
}
