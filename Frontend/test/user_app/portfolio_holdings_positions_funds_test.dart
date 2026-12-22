import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/account/data/broker_repository.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/apps/user/dashboard/data/mock_user_dashboard_repository.dart';
import 'package:wise_investor/apps/user/dashboard/utils/inr_formatter.dart';
import 'package:wise_investor/apps/user/portfolio/data/broker_portfolio_repository.dart';
import 'package:wise_investor/apps/user/portfolio/models/broker_portfolio_models.dart';
import 'package:wise_investor/apps/user/portfolio/widgets/broker_portfolio_workspace.dart';
import 'package:wise_investor/apps/user/screens/user_home_screen.dart';
import 'package:wise_investor/apps/user/shared/broker_boundary.dart';
import 'package:wise_investor/shared/components/components.dart';

import '../support/fake_auth_service.dart';

class _ForbiddenHttpOverrides extends HttpOverrides {
  @override
  HttpClient createHttpClient(SecurityContext? context) {
    throw StateError(
      'Demo Holdings, Positions & Funds UI must not make live network or broker API calls.',
    );
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  ConnectedBrokerAccount makeAccount(
    String id,
    String clientId,
    String alias, {
    double margin = 500000.00,
    BrokerAccountStatus status = BrokerAccountStatus.connected,
  }) {
    return ConnectedBrokerAccount(
      id: id,
      brokerCode: 'ZERODHA',
      brokerName: 'Zerodha',
      brokerClientId: clientId,
      accountAlias: alias,
      status: status,
      lastAuthenticatedAt: DateTime(2026, 11, 30, 9, 15),
      lastSyncAt: DateTime(2026, 11, 30, 9, 15),
      availableDemoMargin: margin,
      isSimulated: true,
    );
  }

  group('BrokerPortfolioModels & MockBrokerPortfolioRepository', () {
    test('produces deterministic account-scoped snapshots and rejects disconnected accounts', () async {
      final now = DateTime(2026, 11, 30, 11, 0);
      final repo = MockBrokerPortfolioRepository(clock: () => now);
      final acc1 = makeAccount('BRK-1', 'ZD-DEMO-101', 'Personal Trading');
      final acc2 = makeAccount(
        'BRK-2',
        'ZD-DEMO-102',
        'HUF Trading',
        margin: 650000.00,
      );
      final expired = makeAccount(
        'BRK-3',
        'ZD-DEMO-103',
        'Expired Account',
        status: BrokerAccountStatus.reconnectRequired,
      );

      expect(repo.getSnapshotForAccount(expired), isNull);

      final snap1A = repo.getSnapshotForAccount(acc1)!;
      final snap1B = await repo.fetchPortfolioForAccount(acc1);
      final snap2 = repo.getSnapshotForAccount(acc2)!;

      // Deterministic repeatability for same account
      expect(snap1A.isSimulated, isTrue);
      expect(snap1A.holdings.length, snap1B.holdings.length);
      expect(
        snap1A.holdingsSummary.totalCurrentValue,
        snap1B.holdingsSummary.totalCurrentValue,
      );

      // Strictly scoped to requested account
      expect(snap1A.account.id, acc1.id);
      expect(snap1A.funds.brokerAccountId, acc1.id);
      expect(snap1A.funds.supportsWithdrawableCashDistinction, isFalse);
      expect(
        snap1A.holdings.every((h) => h.brokerAccountId == acc1.id),
        isTrue,
      );
      expect(
        snap1A.positions.every((p) => p.brokerAccountId == acc1.id),
        isTrue,
      );

      // Different accounts receive distinct datasets
      expect(snap2.funds.brokerAccountId, acc2.id);
      expect(
        snap2.holdings.map((h) => h.tradingSymbol).toList(),
        isNot(snap1A.holdings.map((h) => h.tradingSymbol).toList()),
      );
      expect(snap2.funds.availableMargin, isNot(snap1A.funds.availableMargin));
    });

    test('computes exact holdings summary and separates realized vs unrealized position P&L', () {
      final acc = makeAccount('BRK-1', 'ZD-DEMO-101', 'Personal');
      final repo = MockBrokerPortfolioRepository(
        clock: () => DateTime(2026, 11, 30, 11, 0),
      );
      final snap = repo.getSnapshotForAccount(acc)!;

      // Verify holdings summary sums match row-by-row math
      final expectedInvested = snap.holdings.fold<double>(
        0.0,
        (sum, h) => sum + (h.quantity * h.averagePrice),
      );
      final expectedCurrent = snap.holdings.fold<double>(
        0.0,
        (sum, h) => sum + (h.quantity * h.currentPrice),
      );
      expect(
        snap.holdingsSummary.totalInvestedValue,
        closeTo(expectedInvested, 0.001),
      );
      expect(
        snap.holdingsSummary.totalCurrentValue,
        closeTo(expectedCurrent, 0.001),
      );
      expect(
        snap.holdingsSummary.totalUnrealizedPnl,
        closeTo(expectedCurrent - expectedInvested, 0.001),
      );

      // Verify closed positions always have netQuantity == 0 and unrealizedPnl == 0
      final closedPositions = snap.positions.where((p) => p.isClosed).toList();
      final openPositions = snap.positions.where((p) => p.isOpen).toList();
      expect(closedPositions, isNotEmpty);
      expect(openPositions, isNotEmpty);

      for (final closed in closedPositions) {
        expect(closed.netQuantity, 0);
        expect(closed.unrealizedPnl, 0.0);
        expect(closed.netPnl, closed.realizedPnl);
      }

      for (final open in openPositions) {
        expect(open.netQuantity, isNot(0));
        expect(
          open.netPnl,
          closeTo(open.realizedPnl + open.unrealizedPnl, 0.001),
        );
      }

      expect(
        snap.positionsSummary.totalNetPnl,
        closeTo(
          snap.positionsSummary.totalRealizedPnl +
              snap.positionsSummary.totalUnrealizedPnl,
          0.001,
        ),
      );
    });
  });

  group('BrokerPortfolioWorkspace Account Switching & Empty/Error States', () {
    testWidgets(
      'shows empty state with no fake holdings when 0 accounts exist and navigates to Broker Connections without network calls',
      (WidgetTester tester) async {
        await HttpOverrides.runZoned(() async {
          final brokerRepo = MockBrokerRepository(
            clock: () => DateTime(2026, 11, 30, 11, 0),
          );
          final portfolioRepo = MockBrokerPortfolioRepository(
            clock: () => DateTime(2026, 11, 30, 11, 0),
          );
          addTearDown(brokerRepo.dispose);

          await tester.pumpWidget(
            MaterialApp(
              theme: UserTheme.light,
              home: Scaffold(
                body: SingleChildScrollView(
                  padding: const EdgeInsets.all(16),
                  child: BrokerPortfolioWorkspace(
                    brokerRepository: brokerRepo,
                    portfolioRepository: portfolioRepo,
                  ),
                ),
              ),
            ),
          );
          await tester.pumpAndSettle();

          // Explicit simulation disclosure & empty state — no fake portfolio values shown
          expect(find.text('Simulated portfolio data'), findsOneWidget);
          expect(find.text('No Broker Account Connected'), findsOneWidget);
          expect(find.text('Connect Broker'), findsOneWidget);
          expect(find.text('Funds & Margin'), findsNothing);
          expect(find.text('RELIANCE'), findsNothing);
          expect(find.text('TATAMOTORS'), findsNothing);

          // Route to Broker Connections screen and connect 1 Zerodha account
          await tester.tap(find.text('Connect Broker'));
          await tester.pumpAndSettle();
          expect(find.text('Broker Connections'), findsOneWidget);

          await tester.ensureVisible(find.text('Connect').first);

          await tester.tap(find.text('Connect').first);
          await tester.pumpAndSettle();
          await tester.ensureVisible(find.text('Connect simulated account'));
          await tester.tap(find.text('Connect simulated account'));
          await tester.pumpAndSettle();

          // Navigate back to Portfolio workspace
          await tester.pageBack();
          await tester.pumpAndSettle();

          // 1 account is preselected and its simulated portfolio appears
          expect(find.text('Preselected'), findsOneWidget);
          expect(find.text('Funds & Margin'), findsWidgets);
          expect(find.text('Holdings (5)'), findsOneWidget);
          expect(find.text('Positions (4)'), findsOneWidget);
          expect(find.text('RELIANCE'), findsOneWidget);
          expect(find.text('TATAMOTORS'), findsOneWidget);
          expect(
            find.textContaining('not connected to a live broker account'),
            findsOneWidget,
          );
        }, createHttpClient: _ForbiddenHttpOverrides().createHttpClient);
      },
    );

    testWidgets(
      'switches cleanly between two connected accounts without silent switching and supports holdings/positions filters',
      (WidgetTester tester) async {
        final now = DateTime(2026, 11, 30, 11, 0);
        final acc1 = makeAccount('BRK-1', 'ZD-DEMO-101', 'Personal Trading');
        final acc2 = makeAccount(
          'BRK-2',
          'ZD-DEMO-102',
          'HUF Trading',
          margin: 650000.00,
        );
        final brokerRepo = MockBrokerRepository(
          initialAccounts: <ConnectedBrokerAccount>[acc1, acc2],
          clock: () => now,
        );
        final portfolioRepo = MockBrokerPortfolioRepository(clock: () => now);
        addTearDown(brokerRepo.dispose);

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: Scaffold(
              body: SingleChildScrollView(
                padding: const EdgeInsets.all(16),
                child: BrokerPortfolioWorkspace(
                  brokerRepository: brokerRepo,
                  portfolioRepository: portfolioRepo,
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        // With 2 accounts, explicit choice is required; no account data leaks beforehand
        expect(find.text('2 Accounts'), findsOneWidget);
        expect(find.text('Holdings (5)'), findsNothing);
        expect(find.text('Funds & Margin'), findsNothing);

        // Select Account 1 explicitly
        await tester.ensureVisible(
          find.byType(DropdownButtonFormField<String?>),
        );
        await tester.tap(find.byType(DropdownButtonFormField<String?>));
        await tester.pumpAndSettle();
        await tester.tap(
          find.text('Zerodha • Personal Trading (ZD-DEMO-101)').last,
        );
        await tester.pumpAndSettle();

        expect(find.text('Holdings (5)'), findsOneWidget);
        expect(find.text('RELIANCE'), findsOneWidget);
        expect(find.text('ICICIBANK'), findsNothing);
        expect(find.text(InrFormatter.format(500000.00)), findsWidgets);

        // Adding a 3rd account must NOT silently switch away from Account 1
        await brokerRepo.connectAccount(
          brokerCode: 'ZERODHA',
          accountAlias: 'Swing Desk',
          brokerClientId: 'ZD-DEMO-103',
        );
        await tester.pumpAndSettle();
        expect(find.text('3 Accounts'), findsOneWidget);
        expect(find.text('RELIANCE'), findsOneWidget);

        // Explicitly switch to Account 2 -> Holdings, Positions & Funds update
        await tester.ensureVisible(
          find.byType(DropdownButtonFormField<String?>),
        );
        await tester.tap(find.byType(DropdownButtonFormField<String?>));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Zerodha • HUF Trading (ZD-DEMO-102)').last);
        await tester.pumpAndSettle();

        expect(find.text('Holdings (4)'), findsOneWidget);
        expect(find.text('ICICIBANK'), findsOneWidget);
        expect(find.text('RELIANCE'), findsNothing);
        expect(find.text(InrFormatter.format(650000.00)), findsWidgets);

        // Filter positions by Closed -> shows AXISBANK and hides open BANKNIFTY
        final closedChip = find.byWidgetPredicate(
          (w) =>
              w is Semantics &&
              w.properties.label == 'Filter positions by Closed',
        );
        await tester.ensureVisible(closedChip);
        await tester.tap(closedChip);
        await tester.pumpAndSettle();
        expect(find.text('AXISBANK'), findsOneWidget);
        expect(find.text('BANKNIFTY26DEC52000PE'), findsNothing);

        // Search holdings for SUNPHARMA
        await tester.ensureVisible(find.byType(AppSearchTextField));
        await tester.enterText(find.byType(AppSearchTextField), 'SUNPHARMA');
        await tester.pumpAndSettle();
        expect(
          find.descendant(
            of: find.byType(AppDataTable<BrokerHoldingItem>),
            matching: find.text('SUNPHARMA'),
          ),
          findsOneWidget,
        );
        expect(find.text('ICICIBANK'), findsNothing);
      },
    );

    testWidgets('handles async portfolio fetch error and retry cleanly', (
      WidgetTester tester,
    ) async {
      final now = DateTime(2026, 11, 30, 11, 0);
      final acc = makeAccount('BRK-1', 'ZD-DEMO-101', 'Personal');
      final brokerRepo = MockBrokerRepository(
        initialAccounts: <ConnectedBrokerAccount>[acc],
        clock: () => now,
      );
      addTearDown(brokerRepo.dispose);

      // Repository returning null from getSnapshotForAccount so async fetch runs
      final failingRepo = _AsyncOnlyMockPortfolioRepo(
        delegate: MockBrokerPortfolioRepository(clock: () => now),
        shouldFail: true,
      );

      await tester.pumpWidget(
        MaterialApp(
          theme: UserTheme.light,
          home: Scaffold(
            body: SingleChildScrollView(
              padding: const EdgeInsets.all(16),
              child: BrokerPortfolioWorkspace(
                brokerRepository: brokerRepo,
                portfolioRepository: failingRepo,
              ),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Unable to Load Broker Portfolio'), findsOneWidget);
      expect(find.text('Retry'), findsOneWidget);

      failingRepo.shouldFail = false;
      await tester.ensureVisible(find.text('Retry'));
      await tester.tap(find.text('Retry'));
      await tester.pumpAndSettle();

      expect(find.text('Funds & Margin'), findsWidgets);
      expect(find.text('RELIANCE'), findsOneWidget);
    });
  });

  group('Responsive Layout & Light/Dark Themes in UserHomeScreen', () {
    testWidgets(
      'renders Holdings, Positions & Funds from Dashboard Holdings & Funds across Mobile, Tablet, and Desktop in Light and Dark themes without overflow',
      (WidgetTester tester) async {
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        tester.view.devicePixelRatio = 1.0;

        final now = DateTime(2026, 11, 30, 11, 0);
        final acc = makeAccount('BRK-1', 'ZD-DEMO-101', 'Personal Trading');
        final brokerRepo = MockBrokerRepository(
          initialAccounts: <ConnectedBrokerAccount>[acc],
          clock: () => now,
        );
        final portfolioRepo = MockBrokerPortfolioRepository(clock: () => now);
        addTearDown(brokerRepo.dispose);

        Widget buildApp(ThemeData theme) => MaterialApp(
          theme: theme,
          home: UserHomeScreen(
            environmentLabel: 'development',
            authService: FakeAuthService(
              initialSession: FakeAuthService.authenticatedSession(),
            ),
            repository: const MockUserDashboardRepository(),
            brokerRepository: brokerRepo,
            portfolioRepository: portfolioRepo,
            clock: () => now,
          ),
        );

        // Mobile (360x780) Light Theme -> uses compact cards instead of AppDataTable for holdings/positions
        tester.view.physicalSize = const Size(360, 780);
        await tester.pumpWidget(buildApp(UserTheme.light));
        await tester.pumpAndSettle();
        await tester.ensureVisible(find.text('Holdings & Funds'));
        await tester.tap(find.text('Holdings & Funds'));
        await tester.pumpAndSettle();

        expect(find.text('Broker Holdings, Positions & Funds'), findsOneWidget);
        expect(find.text('RELIANCE'), findsOneWidget);
        expect(find.text('TATAMOTORS'), findsOneWidget);
        expect(find.text('Category Summary'), findsOneWidget);
        // On mobile only Category Summary uses AppDataTable (not Holdings/Positions)
        expect(find.byType(AppDataTable<BrokerHoldingItem>), findsNothing);
        expect(find.byType(AppDataTable<BrokerPositionItem>), findsNothing);
        expect(tester.takeException(), isNull);
        await tester.pageBack();
        await tester.pumpAndSettle();

        // Tablet (800x600) Dark Theme -> uses structured AppDataTable
        tester.view.physicalSize = const Size(800, 600);
        await tester.pumpWidget(buildApp(UserTheme.dark));
        await tester.pumpAndSettle();
        await tester.ensureVisible(find.text('Holdings & Funds'));
        await tester.tap(find.text('Holdings & Funds'));
        await tester.pumpAndSettle();

        expect(find.byType(AppDataTable<BrokerHoldingItem>), findsOneWidget);
        expect(find.byType(AppDataTable<BrokerPositionItem>), findsOneWidget);
        expect(tester.takeException(), isNull);
        await tester.pageBack();
        await tester.pumpAndSettle();

        // Desktop (1280x900) Dark Theme -> structured AppDataTable & Funds tab switching
        tester.view.physicalSize = const Size(1280, 900);
        await tester.pumpWidget(buildApp(UserTheme.dark));
        await tester.pumpAndSettle();
        await tester.ensureVisible(find.text('Holdings & Funds'));
        await tester.tap(find.text('Holdings & Funds'));
        await tester.pumpAndSettle();

        expect(find.byType(AppDataTable<BrokerHoldingItem>), findsOneWidget);
        expect(find.byType(AppDataTable<BrokerPositionItem>), findsOneWidget);

        final fundsTab = find.text('Funds & Margin').first;
        await tester.ensureVisible(fundsTab);
        await tester.tap(fundsTab);
        await tester.pumpAndSettle();
        expect(find.text('Available Balance'), findsOneWidget);
        expect(find.text('Used Margin'), findsOneWidget);
        expect(find.text('Available Margin'), findsOneWidget);
        expect(find.text('Collateral'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );
  });
}

class _AsyncOnlyMockPortfolioRepo implements BrokerPortfolioRepository {
  _AsyncOnlyMockPortfolioRepo({
    required this.delegate,
    required this.shouldFail,
  });

  final MockBrokerPortfolioRepository delegate;
  bool shouldFail;

  @override
  BrokerAccountPortfolioSnapshot? getSnapshotForAccount(
    ConnectedBrokerAccount account,
  ) => null;

  @override
  Future<BrokerAccountPortfolioSnapshot> fetchPortfolioForAccount(
    ConnectedBrokerAccount account,
  ) async {
    if (shouldFail) {
      throw StateError('Simulated fetch failure');
    }
    return delegate.fetchPortfolioForAccount(account);
  }
}
