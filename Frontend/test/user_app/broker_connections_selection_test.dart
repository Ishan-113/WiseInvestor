import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/account/data/broker_repository.dart';
import 'package:wise_investor/apps/user/account/screens/broker_connections_screen.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/apps/user/markets/data/market_repository.dart';
import 'package:wise_investor/apps/user/recommendations/data/recommendation_repository.dart';
import 'package:wise_investor/apps/user/screens/user_home_screen.dart';
import 'package:wise_investor/apps/user/shared/broker_boundary.dart';
import 'package:wise_investor/apps/user/trading/data/order_repository.dart';
import 'package:wise_investor/apps/user/trading/screens/trade_workspace.dart';
import 'package:wise_investor/apps/user/trading/widgets/broker_account_selector.dart';
import 'package:wise_investor/shared/components/components.dart';

import '../support/fake_auth_service.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('MockBrokerRepository & Multi-Broker Architecture', () {
    test('starts with zero accounts, lists Zerodha first, and enforces multi-account rules', () async {
      final now = DateTime(2026, 11, 30, 10, 0);
      final repo = MockBrokerRepository(clock: () => now);
      addTearDown(repo.dispose);

      expect(repo.accounts, isEmpty);
      expect(repo.usableAccounts, isEmpty);
      expect(repo.availableBrokers.first.brokerCode, 'ZERODHA');
      expect(repo.availableBrokers.first.isEnabledForDemo, isTrue);
      expect(repo.availableBrokers.length, greaterThanOrEqualTo(2));

      // Connect first Zerodha account
      final acc1 = await repo.connectAccount(
        brokerCode: 'ZERODHA',
        accountAlias: 'Primary Kite',
        brokerClientId: 'ZD-101',
      );
      expect(acc1.isSimulated, isTrue);
      expect(acc1.isUsableForOrders, isTrue);
      expect(repo.accounts.length, 1);

      // Duplicate client ID rejected
      await expectLater(
        repo.connectAccount(
          brokerCode: 'ZERODHA',
          accountAlias: 'Duplicate',
          brokerClientId: 'zd-101',
        ),
        throwsStateError,
      );
      expect(repo.errorMessage, isNotNull);
      repo.clearError();
      expect(repo.errorMessage, isNull);

      // Connect second Zerodha account independently
      final acc2 = await repo.connectAccount(
        brokerCode: 'ZERODHA',
        accountAlias: 'HUF Trading',
        brokerClientId: 'ZD-102',
      );
      expect(repo.accounts.length, 2);
      expect(repo.usableAccounts.length, 2);
      expect(acc2.id, isNot(acc1.id));

      // Reconnect required excludes account from usableAccounts until reconnected
      repo.markReconnectRequired(acc1.id);
      expect(
        repo.accounts.firstWhere((a) => a.id == acc1.id).status,
        BrokerAccountStatus.reconnectRequired,
      );
      expect(repo.usableAccounts.map((a) => a.id), <String>[acc2.id]);

      await repo.reconnectAccount(acc1.id);
      expect(repo.usableAccounts.length, 2);

      // Planned non-demo broker adapter throws safely without mutating accounts
      await expectLater(
        repo.connectAccount(
          brokerCode: 'UPSTOX',
          accountAlias: 'Upstox Demo',
          brokerClientId: 'UP-101',
        ),
        throwsStateError,
      );
      expect(repo.usableAccounts.length, 2);

      // Disconnect removes account
      await repo.disconnectAccount(acc1.id);
      expect(repo.accounts.map((a) => a.id), <String>[acc2.id]);
    });
  });

  group('BrokerAccountSelectionHelper Reconciliation', () {
    ConnectedBrokerAccount makeAcc(
      String id,
      String alias, {
      BrokerAccountStatus status = BrokerAccountStatus.connected,
    }) {
      return ConnectedBrokerAccount(
        id: id,
        brokerCode: 'ZERODHA',
        brokerName: 'Zerodha',
        brokerClientId: id,
        accountAlias: alias,
        status: status,
        lastAuthenticatedAt: DateTime(2026, 11, 30, 9, 0),
        lastSyncAt: DateTime(2026, 11, 30, 9, 0),
        availableDemoMargin: 500000,
      );
    }

    test('handles 0, 1, and multiple accounts without silent switching', () {
      // 0 accounts -> no selection
      final zero = BrokerAccountSelectionHelper.reconcile(
        allAccounts: const [],
        currentSelectedId: null,
        hasExplicitSelection: false,
      );
      expect(zero.hasNoUsableAccounts, isTrue);
      expect(zero.selectedAccount, isNull);

      final a1 = makeAcc('ZD-1', 'Personal');
      final a2 = makeAcc('ZD-2', 'HUF');
      final a3 = makeAcc('ZD-3', 'Swing');

      // 1 account -> preselected
      final one = BrokerAccountSelectionHelper.reconcile(
        allAccounts: <ConnectedBrokerAccount>[a1],
        currentSelectedId: null,
        hasExplicitSelection: false,
      );
      expect(one.hasSingleAccount, isTrue);
      expect(one.selectedAccountId, 'ZD-1');
      expect(one.hasExplicitSelection, isFalse);

      // Transition 1 preselected -> 2 accounts clears selection so user chooses explicitly
      final twoFromPreselected = BrokerAccountSelectionHelper.reconcile(
        allAccounts: <ConnectedBrokerAccount>[a1, a2],
        currentSelectedId: one.selectedAccountId,
        hasExplicitSelection: one.hasExplicitSelection,
      );
      expect(twoFromPreselected.hasMultipleAccounts, isTrue);
      expect(twoFromPreselected.selectedAccountId, isNull);
      expect(twoFromPreselected.selectionClearedNotice, isTrue);

      // User explicitly picks ZD-2, then a 3rd account ZD-3 is added -> ZD-2 is preserved
      final threeWithExplicit = BrokerAccountSelectionHelper.reconcile(
        allAccounts: <ConnectedBrokerAccount>[a1, a2, a3],
        currentSelectedId: 'ZD-2',
        hasExplicitSelection: true,
      );
      expect(threeWithExplicit.selectedAccountId, 'ZD-2');
      expect(threeWithExplicit.selectionClearedNotice, isFalse);

      // If ZD-2 disconnects while ZD-1 and ZD-3 remain -> clears instead of silently switching
      final afterDisconnect = BrokerAccountSelectionHelper.reconcile(
        allAccounts: <ConnectedBrokerAccount>[a1, a3],
        currentSelectedId: 'ZD-2',
        hasExplicitSelection: true,
      );
      expect(afterDisconnect.selectedAccountId, isNull);
      expect(afterDisconnect.selectionClearedNotice, isTrue);
    });
  });

  group('BrokerConnectionsScreen & AccountWorkspace Interactions', () {
    testWidgets(
      'displays optional empty state, loading/error/success states, reconnect, and disconnect confirmation',
      (WidgetTester tester) async {
        final repo = MockBrokerRepository(
          simulatedDelay: const Duration(milliseconds: 50),
          simulateConnectError: true,
          clock: () => DateTime(2026, 11, 30, 10, 0),
        );
        addTearDown(repo.dispose);

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: BrokerConnectionsScreen(brokerRepository: repo),
          ),
        );
        await tester.pumpAndSettle();

        // Optional empty state & Zerodha first
        expect(find.text('No Broker Accounts Connected'), findsOneWidget);
        expect(
          find.textContaining('Connecting a broker is optional'),
          findsOneWidget,
        );
        expect(find.text('Zerodha'), findsOneWidget);
        expect(find.text('Upstox'), findsOneWidget);

        // Attempt connect while simulateConnectError = true -> error inside dialog
        await tester.tap(find.text('Connect Zerodha (Demo)').first);
        await tester.pumpAndSettle();
        await tester.tap(find.text('Connect Demo Account'));
        await tester.pump(const Duration(milliseconds: 20));
        expect(find.byType(CircularProgressIndicator), findsWidgets);
        await tester.pumpAndSettle();
        expect(find.text('Connection Failed'), findsOneWidget);

        // Fix error and retry -> succeeds
        repo.simulateConnectError = false;
        await tester.tap(find.text('Connect Demo Account'));
        await tester.pumpAndSettle();
        expect(find.text('Broker Connection Updated'), findsOneWidget);
        expect(find.text('Connected Broker Accounts (1)'), findsOneWidget);
        expect(find.text('Personal Trading'), findsOneWidget);
        expect(find.text('Connected (Demo)'), findsOneWidget);

        // Simulate session expiry -> Reconnect Required -> Reconnect restores Connected (Demo)
        await tester.ensureVisible(
          find.byTooltip('Account simulation options'),
        );
        await tester.tap(find.byTooltip('Account simulation options'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Simulate Session Expiry'));
        await tester.pumpAndSettle();
        expect(find.text('Reconnect Required (Demo)'), findsOneWidget);
        expect(find.text('Reconnect'), findsOneWidget);

        await tester.ensureVisible(find.text('Reconnect'));
        await tester.tap(find.text('Reconnect'));
        await tester.pumpAndSettle();
        expect(find.text('Connected (Demo)'), findsOneWidget);

        // Disconnect dialog: Keep Connected keeps it; Disconnect Account removes it
        await tester.ensureVisible(find.text('Disconnect'));
        await tester.tap(find.text('Disconnect'));
        await tester.pumpAndSettle();
        expect(find.text('Disconnect Broker Account'), findsOneWidget);
        await tester.tap(find.text('Keep Connected'));
        await tester.pumpAndSettle();
        expect(find.text('Connected Broker Accounts (1)'), findsOneWidget);

        await tester.ensureVisible(find.text('Disconnect'));
        await tester.tap(find.text('Disconnect'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Disconnect Account'));
        await tester.pumpAndSettle();
        expect(find.text('No Broker Accounts Connected'), findsOneWidget);
      },
    );
  });

  group(
    'Trade Broker Selection: 0, 1, Multiple Accounts & Connect-Return Flow',
    () {
      testWidgets(
        'Equity Trade enforces 0-account block, connect-return-to-review without auto-submit, 1-account preselect, and multi-account explicit selection',
        (WidgetTester tester) async {
          const marketRepo = MockMarketRepository();
          final orderRepo = MockOrderRepository(
            clock: () => DateTime(2026, 11, 30, 14, 30),
          );
          const recRepo = MockRecommendationRepository();
          final brokerRepo = MockBrokerRepository(
            clock: () => DateTime(2026, 11, 30, 14, 30),
          );
          addTearDown(orderRepo.dispose);
          addTearDown(brokerRepo.dispose);

          final initialOrdersCount = orderRepo.orders.length;

          await tester.pumpWidget(
            MaterialApp(
              theme: UserTheme.light,
              home: Scaffold(
                body: SingleChildScrollView(
                  padding: const EdgeInsets.all(16),
                  child: TradeWorkspace(
                    marketRepository: marketRepo,
                    orderRepository: orderRepo,
                    recommendationRepository: recRepo,
                    brokerGateway: const SimulatedBrokerGateway(),
                    brokerRepository: brokerRepo,
                    onSelectRecommendation: (_) {},
                  ),
                ),
              ),
            ),
          );
          await tester.pumpAndSettle();

          // 1. ZERO ACCOUNTS: blocked from submitting
          expect(find.text('No Broker Account Connected'), findsOneWidget);
          expect(find.text('Connect Broker to Submit'), findsOneWidget);
          expect(find.text('Review Buy Order'), findsNothing);
          await tester.ensureVisible(find.text('Connect Broker to Submit'));
          await tester.tap(find.text('Connect Broker to Submit'));
          await tester.pumpAndSettle();
          expect(find.text('Review Demonstration Order'), findsNothing);
          expect(orderRepo.orders.length, initialOrdersCount);

          // 2. CONNECT & RETURN TO REVIEW (never auto-submits!)
          await tester.ensureVisible(find.text('Connect Broker'));
          await tester.tap(find.text('Connect Broker'));
          await tester.pumpAndSettle();

          expect(find.text('Broker Connections'), findsOneWidget);
          expect(
            find.text('Connect a Broker Account to Continue'),
            findsOneWidget,
          );

          await tester.tap(find.text('Connect Zerodha (Demo)').first);
          await tester.pumpAndSettle();
          await tester.tap(find.text('Connect Demo Account'));
          await tester.pumpAndSettle();

          // Must NOT auto-submit while connecting
          expect(orderRepo.orders.length, initialOrdersCount);
          expect(find.text('Ready to Return to Order Review'), findsOneWidget);

          await tester.tap(find.text('Return to Order Review'));
          await tester.pumpAndSettle();

          // Returned directly to Review dialog for the 1 preselected account, still NOT submitted
          expect(find.text('Review Demonstration Order'), findsOneWidget);
          expect(
            find.descendant(
              of: find.byType(AlertDialog),
              matching: find.text('Zerodha • Personal Trading (ZD-DEMO-101)'),
            ),
            findsOneWidget,
          );
          expect(orderRepo.orders.length, initialOrdersCount);

          // Go back to Edit Order and verify 1-account preselection is shown
          await tester.tap(find.text('Edit Order'));
          await tester.pumpAndSettle();
          expect(find.text('Preselected (Demo)'), findsOneWidget);
          expect(
            find.text('Zerodha • Personal Trading (ZD-DEMO-101)'),
            findsOneWidget,
          );

          // 3. MULTIPLE ACCOUNTS: connect second Zerodha account -> requires explicit selection
          await brokerRepo.connectAccount(
            brokerCode: 'ZERODHA',
            accountAlias: 'HUF Trading',
            brokerClientId: 'ZD-DEMO-102',
          );
          await tester.pumpAndSettle();

          expect(find.text('Select Broker Account'), findsOneWidget);
          expect(find.text('2 Accounts'), findsOneWidget);
          expect(find.text('Review Buy Order'), findsOneWidget);

          // Tapping Review without choosing an account shows error & blocks dialog
          await tester.ensureVisible(find.text('Review Buy Order'));
          await tester.tap(find.text('Review Buy Order'));
          await tester.pumpAndSettle();
          expect(
            find.text('Select a broker account before reviewing this order.'),
            findsOneWidget,
          );
          expect(find.text('Review Demonstration Order'), findsNothing);

          // Select second account explicitly
          await tester.ensureVisible(
            find.byType(DropdownButtonFormField<String?>),
          );
          await tester.tap(find.byType(DropdownButtonFormField<String?>));
          await tester.pumpAndSettle();
          await tester.tap(
            find.text('Zerodha • HUF Trading (ZD-DEMO-102)').last,
          );
          await tester.pumpAndSettle();

          // Connecting a 3rd account must NOT silently switch away from HUF Trading
          await brokerRepo.connectAccount(
            brokerCode: 'ZERODHA',
            accountAlias: 'Long Term',
            brokerClientId: 'ZD-DEMO-103',
          );
          await tester.pumpAndSettle();
          expect(find.text('3 Accounts'), findsOneWidget);

          // Review preserves HUF Trading -> submit -> confirmation & repository preserve HUF Trading
          await tester.ensureVisible(find.text('Review Buy Order'));
          await tester.tap(find.text('Review Buy Order'));
          await tester.pumpAndSettle();
          expect(find.text('Review Demonstration Order'), findsOneWidget);
          expect(
            find.text('Zerodha • HUF Trading (ZD-DEMO-102)'),
            findsWidgets,
          );

          await tester.tap(find.text('Submit Demo Order'));
          await tester.pumpAndSettle();

          expect(orderRepo.orders.length, initialOrdersCount + 1);
          expect(
            orderRepo.orders.first.brokerAccountLabel,
            'Zerodha • HUF Trading (ZD-DEMO-102)',
          );
          expect(
            find.text(
              'Selected Account (Demo): Zerodha • HUF Trading (ZD-DEMO-102)',
            ),
            findsOneWidget,
          );
        },
      );

      testWidgets(
        'Multi-Leg Strategy enforces 0-account block, 1-account preselect, and multi-account persistence through Review and Submission',
        (WidgetTester tester) async {
          const marketRepo = MockMarketRepository();
          final orderRepo = MockOrderRepository(
            clock: () => DateTime(2026, 11, 30, 14, 30),
          );
          const recRepo = MockRecommendationRepository();
          final brokerRepo = MockBrokerRepository(
            clock: () => DateTime(2026, 11, 30, 14, 30),
          );
          addTearDown(orderRepo.dispose);
          addTearDown(brokerRepo.dispose);

          final initialStrategies = orderRepo.strategyExecutions.length;

          await tester.pumpWidget(
            MaterialApp(
              theme: UserTheme.light,
              home: Scaffold(
                body: SingleChildScrollView(
                  padding: const EdgeInsets.all(16),
                  child: TradeWorkspace(
                    marketRepository: marketRepo,
                    orderRepository: orderRepo,
                    recommendationRepository: recRepo,
                    brokerGateway: const SimulatedBrokerGateway(),
                    brokerRepository: brokerRepo,
                    initialTab: TradeModeTab.strategy,
                    onSelectRecommendation: (_) {},
                  ),
                ),
              ),
            ),
          );
          await tester.pumpAndSettle();

          // 0 accounts -> blocked
          expect(find.text('No Broker Account Connected'), findsOneWidget);
          expect(find.text('Connect Broker to Submit'), findsOneWidget);
          expect(find.text('Review Strategy'), findsNothing);

          // Connect 1st account via UI -> Return to Order Review -> never auto-submits
          await tester.ensureVisible(find.text('Connect Broker'));
          await tester.tap(find.text('Connect Broker'));
          await tester.pumpAndSettle();
          await tester.tap(find.text('Connect Zerodha (Demo)').first);
          await tester.pumpAndSettle();
          await tester.tap(find.text('Connect Demo Account'));
          await tester.pumpAndSettle();
          expect(orderRepo.strategyExecutions.length, initialStrategies);

          await tester.tap(find.text('Return to Order Review'));
          await tester.pumpAndSettle();
          expect(
            find.text('SIMULATED STRATEGY SUBMISSION ONLY'),
            findsOneWidget,
          );
          expect(
            find.descendant(
              of: find.byType(AlertDialog),
              matching: find.text('Zerodha • Personal Trading (ZD-DEMO-101)'),
            ),
            findsOneWidget,
          );
          expect(orderRepo.strategyExecutions.length, initialStrategies);

          await tester.tap(find.text('Back to Edit'));
          await tester.pumpAndSettle();
          expect(find.text('Preselected (Demo)'), findsOneWidget);

          // Connect 2nd account -> explicit selection required
          await brokerRepo.connectAccount(
            brokerCode: 'ZERODHA',
            accountAlias: 'Options Desk',
            brokerClientId: 'ZD-DEMO-102',
          );
          await tester.pumpAndSettle();

          await tester.ensureVisible(find.text('Review Strategy'));
          await tester.tap(find.text('Review Strategy'));
          await tester.pumpAndSettle();
          expect(
            find.text(
              'Select a broker account before reviewing this strategy.',
            ),
            findsOneWidget,
          );

          await tester.ensureVisible(
            find.byType(DropdownButtonFormField<String?>),
          );
          await tester.tap(find.byType(DropdownButtonFormField<String?>));
          await tester.pumpAndSettle();
          await tester.tap(
            find.text('Zerodha • Options Desk (ZD-DEMO-102)').last,
          );
          await tester.pumpAndSettle();

          await tester.ensureVisible(find.text('Review Strategy'));
          await tester.tap(find.text('Review Strategy'));
          await tester.pumpAndSettle();
          expect(
            find.text('Zerodha • Options Desk (ZD-DEMO-102)'),
            findsWidgets,
          );

          await tester.tap(find.text('Submit Simulated Strategy'));
          await tester.pumpAndSettle();

          expect(orderRepo.strategyExecutions.length, initialStrategies + 1);
          final exec = orderRepo.strategyExecutions.first;
          expect(
            exec.brokerAccountLabel,
            'Zerodha • Options Desk (ZD-DEMO-102)',
          );
          expect(
            find.text(
              'Selected Account (Demo): Zerodha • Options Desk (ZD-DEMO-102)',
            ),
            findsOneWidget,
          );
        },
      );
    },
  );

  group('Shell Integration, Themes & Responsive Verification', () {
    testWidgets(
      'Dashboard allows full exploration with 0 brokers, navigates to Account, and renders cleanly on Mobile/Tablet/Desktop in Light & Dark themes',
      (WidgetTester tester) async {
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        tester.view.devicePixelRatio = 1.0;

        Widget buildShell(ThemeData theme) => MaterialApp(
          theme: theme,
          home: UserHomeScreen(
            environmentLabel: 'development',
            authService: FakeAuthService(
              initialSession: FakeAuthService.authenticatedSession(),
            ),
            clock: () => DateTime(2026, 11, 30, 10, 0),
          ),
        );

        // Mobile 360px Light: Dashboard loads with No Broker chip; tapping chip opens Account
        tester.view.physicalSize = const Size(360, 780);
        await tester.pumpWidget(buildShell(UserTheme.light));
        await tester.pumpAndSettle();
        expect(find.text('Portfolio Overview'), findsOneWidget);
        expect(find.text('No Broker'), findsOneWidget);
        expect(tester.takeException(), isNull);

        await tester.tap(find.text('No Broker'));
        await tester.pumpAndSettle();
        expect(find.text('Investor Account & Profile'), findsOneWidget);
        expect(find.text('No Broker Accounts Connected'), findsOneWidget);
        expect(tester.takeException(), isNull);

        // Connect 1 Zerodha account -> header updates to '1 Broker'
        await tester.ensureVisible(find.text('Connect Zerodha (Demo)').first);
        await tester.tap(find.text('Connect Zerodha (Demo)').first);
        await tester.pumpAndSettle();
        await tester.tap(find.text('Connect Demo Account'));
        await tester.pumpAndSettle();
        expect(find.text('1 Broker'), findsOneWidget);
        expect(tester.takeException(), isNull);

        // Mobile More menu lists Allocation, Activity, Account
        await tester.tap(find.text('More'));
        await tester.pumpAndSettle();
        expect(find.text('Account'), findsOneWidget);
        await tester.tap(find.text('Account'));
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull);

        // Short Tablet 800x600 Dark: all 7 destinations in rail with zero overflow
        tester.view.physicalSize = const Size(800, 600);
        await tester.pumpWidget(buildShell(UserTheme.dark));
        await tester.pumpAndSettle();
        expect(find.byType(AppNavigationRailNav), findsOneWidget);
        expect(
          find.descendant(
            of: find.byType(AppNavigationRailNav),
            matching: find.text('Account'),
          ),
          findsOneWidget,
        );
        await tester.tap(
          find.descendant(
            of: find.byType(AppNavigationRailNav),
            matching: find.text('Account'),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('Investor Account & Profile'), findsOneWidget);
        expect(tester.takeException(), isNull);

        // Desktop 1280x900 Dark: sidebar Account + Trade work cleanly
        tester.view.physicalSize = const Size(1280, 900);
        await tester.pumpWidget(buildShell(UserTheme.dark));
        await tester.pumpAndSettle();
        expect(find.byType(AppSidebarNav), findsOneWidget);
        await tester.tap(
          find.descendant(
            of: find.byType(AppSidebarNav),
            matching: find.text('Account'),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('Available Brokers'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );
  });
}
