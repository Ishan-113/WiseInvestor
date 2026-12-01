import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/apps/user/dashboard/data/mock_user_dashboard_repository.dart';
import 'package:wise_investor/apps/user/dashboard/models/user_dashboard_models.dart';
import 'package:wise_investor/apps/user/dashboard/utils/inr_formatter.dart';
import 'package:wise_investor/apps/user/dashboard/widgets/dashboard_header.dart';
import 'package:wise_investor/apps/user/screens/user_home_screen.dart';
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
    testWidgets('renders all six dashboard sections and demo indicators', (
      WidgetTester tester,
    ) async {
      final auth = FakeAuthService(
        initialSession: FakeAuthService.authenticatedSession(),
      );

      await tester.pumpWidget(
        MaterialApp(
          theme: UserTheme.light,
          home: UserHomeScreen(
            environmentLabel: 'development',
            authService: auth,
            clock: () => DateTime(2026, 11, 30, 10, 0),
          ),
        ),
      );
      await tester.pumpAndSettle();

      // A. Header
      expect(find.text('Investment Dashboard'), findsOneWidget);
      expect(find.text('Good morning, Test User'), findsOneWidget);
      expect(find.textContaining('Monday, 30 Nov 2026'), findsOneWidget);
      expect(find.text('Demo Data'), findsOneWidget);
      expect(find.text('Sign out'), findsOneWidget);

      // B. Portfolio Overview
      expect(find.text('Portfolio Overview'), findsOneWidget);
      expect(find.text('Total Invested'), findsOneWidget);
      expect(find.text('₹11,00,000.00'), findsOneWidget);
      expect(find.text('Current Value'), findsOneWidget);
      expect(find.text('₹12,65,000.00'), findsWidgets);
      expect(find.text('Overall Profit / Loss'), findsOneWidget);
      expect(find.text('+₹1,65,000.00'), findsOneWidget);
      expect(find.text('Overall Return'), findsOneWidget);
      expect(find.text('+15.00%'), findsOneWidget);

      // C. Portfolio Performance
      expect(find.text('Portfolio Performance'), findsOneWidget);
      for (final tf in PerformanceTimeframe.values) {
        expect(find.text(tf.label), findsOneWidget);
      }

      // D. Asset Allocation
      expect(find.text('Asset Allocation'), findsOneWidget);
      expect(find.text('Domestic Equities'), findsOneWidget);
      expect(find.text('44.0%'), findsOneWidget);
      expect(find.text('100.0%'), findsWidgets);

      // E. Market Snapshot & Watchlist Preview
      expect(find.text('Market Snapshot & Watchlist'), findsOneWidget);
      expect(find.text('Demo Quotes'), findsOneWidget);
      expect(find.text('NIFTY 50'), findsOneWidget);
      expect(find.text('Reliance Industries Ltd.'), findsOneWidget);

      // F. Recent Activity
      expect(find.text('Recent Activity'), findsOneWidget);
      expect(find.text('Nippon India ETF Nifty 50 BeES'), findsOneWidget);
    });

    testWidgets(
      'selecting chart periods updates performance summary and labels',
      (WidgetTester tester) async {
        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: UserHomeScreen(
              environmentLabel: 'development',
              clock: () => DateTime(2026, 11, 30, 10, 0),
            ),
          ),
        );
        await tester.pumpAndSettle();

        // Default is 1M (+₹46,500.00 (+3.82%))
        expect(find.text('+₹46,500.00 (+3.82%)'), findsOneWidget);

        // Switch to 1W (+₹16,800.00 (+1.35%))
        await tester.ensureVisible(find.text('1W'));
        await tester.tap(find.text('1W'));
        await tester.pumpAndSettle();
        expect(find.text('+₹16,800.00 (+1.35%)'), findsOneWidget);

        // Switch to ALL (+₹1,65,000.00 (+15.00%))
        await tester.ensureVisible(find.text('ALL'));
        await tester.tap(find.text('ALL'));
        await tester.pumpAndSettle();
        expect(find.text('+₹1,65,000.00 (+15.00%)'), findsOneWidget);
      },
    );

    testWidgets('tapping asset allocation row updates center donut readout', (
      WidgetTester tester,
    ) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: UserTheme.light,
          home: UserHomeScreen(
            environmentLabel: 'development',
            clock: () => DateTime(2026, 11, 30, 10, 0),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Total Allocated'), findsOneWidget);

      await tester.ensureVisible(find.text('Fixed Income & Bonds'));
      await tester.tap(find.text('Fixed Income & Bonds'));
      await tester.pumpAndSettle();

      expect(find.text('Total Allocated'), findsNothing);
      expect(find.text('₹2.02L'), findsOneWidget);
    });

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

        Widget buildApp() => MaterialApp(
          theme: UserTheme.light,
          home: UserHomeScreen(
            environmentLabel: 'development',
            authService: FakeAuthService(
              initialSession: FakeAuthService.authenticatedSession(),
            ),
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

        // Tablet (600 - 1023px)
        tester.view.physicalSize = const Size(800, 900);
        await tester.pumpWidget(buildApp());
        await tester.pumpAndSettle();
        expect(find.byType(AppNavigationRailNav), findsOneWidget);
        expect(find.byType(AppBottomNav), findsNothing);
        expect(find.byType(AppSidebarNav), findsNothing);
        expect(tester.takeException(), isNull);

        // Desktop (>= 1024px)
        tester.view.physicalSize = const Size(1280, 900);
        await tester.pumpWidget(buildApp());
        await tester.pumpAndSettle();
        expect(find.byType(AppSidebarNav), findsOneWidget);
        expect(find.byType(AppBottomNav), findsNothing);
        expect(find.byType(AppNavigationRailNav), findsNothing);
        expect(tester.takeException(), isNull);

        // Switch tabs in desktop sidebar
        await tester.tap(find.text('Allocation'));
        await tester.pumpAndSettle();
        expect(find.text('Category Summary'), findsOneWidget);

        await tester.tap(find.text('Watchlist'));
        await tester.pumpAndSettle();
        expect(find.text('Infosys Ltd.'), findsOneWidget);

        await tester.tap(find.text('Activity'));
        await tester.pumpAndSettle();
        expect(find.text('Parag Parikh Flexi Cap Fund'), findsOneWidget);
      },
    );

    testWidgets('supports dark theme and ThemeScope switching', (
      WidgetTester tester,
    ) async {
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

      var context = tester.element(find.text('Investment Dashboard'));
      expect(Theme.of(context).brightness, Brightness.dark);

      final toggleButton = find.byTooltip('Switch to light theme');
      expect(toggleButton, findsOneWidget);
      await tester.tap(toggleButton);
      await tester.pumpAndSettle();

      context = tester.element(find.text('Investment Dashboard'));
      expect(Theme.of(context).brightness, Brightness.light);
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

      await tester.pumpWidget(
        MaterialApp(
          theme: UserTheme.light,
          home: UserHomeScreen(
            environmentLabel: 'development',
            authService: FakeAuthService(
              initialSession: FakeAuthService.authenticatedSession(),
            ),
            clock: () => DateTime(2026, 11, 30, 10, 0),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);

      await tester.tap(find.text('More'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Allocation'));
      await tester.pumpAndSettle();
      expect(find.text('Category Summary'), findsOneWidget);
      expect(tester.takeException(), isNull);

      await tester.tap(find.text('Markets'));
      await tester.pumpAndSettle();
      expect(find.text('Market Discovery'), findsOneWidget);
      expect(tester.takeException(), isNull);

      await tester.tap(find.text('Watchlist'));
      await tester.pumpAndSettle();
      expect(find.text('Infosys Ltd.'), findsOneWidget);
      expect(tester.takeException(), isNull);

      await tester.tap(find.text('Trade'));
      await tester.pumpAndSettle();
      expect(find.text('Equity Order Ticket'), findsOneWidget);
      expect(tester.takeException(), isNull);

      await tester.tap(find.text('More'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Activity'));
      await tester.pumpAndSettle();
      expect(find.text('Parag Parikh Flexi Cap Fund'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  });
}
