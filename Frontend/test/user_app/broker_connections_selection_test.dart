import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/account/data/broker_repository.dart';
import 'package:wise_investor/apps/user/account/screens/broker_connections_screen.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/apps/user/dashboard/data/mock_user_dashboard_repository.dart';
import 'package:wise_investor/apps/user/recommendations/data/recommendation_repository.dart';
import 'package:wise_investor/apps/user/recommendations/data/suggestion_decision_repository.dart';
import 'package:wise_investor/apps/user/recommendations/screens/recommendation_detail_screen.dart';
import 'package:wise_investor/apps/user/screens/user_home_screen.dart';
import 'package:wise_investor/apps/user/shared/broker_boundary.dart';
import 'package:wise_investor/apps/user/trading/data/order_repository.dart';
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

    testWidgets('connected read-only account does not ask to connect again', (
      WidgetTester tester,
    ) async {
      final account = makeAcc(
        'ZD-RO',
        'Read-only Kite',
      ).copyWith(supportsOrders: false);
      final state = BrokerAccountSelectionHelper.reconcile(
        allAccounts: [account],
        currentSelectedId: null,
        hasExplicitSelection: false,
      );
      expect(state.selectedAccount, isNull);
      await tester.pumpWidget(
        MaterialApp(
          theme: UserTheme.light,
          home: Scaffold(
            body: BrokerAccountSelectorCard(
              selectionState: state,
              onAccountSelected: (_) {},
              onConnectOrManageBroker: () {},
            ),
          ),
        ),
      );
      expect(
        find.text('Broker Connected, Trading Unavailable'),
        findsOneWidget,
      );
      expect(find.text('Manage Brokers'), findsOneWidget);
      expect(find.text('Connect Broker'), findsNothing);
    });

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
        await tester.ensureVisible(find.text('Connect').first);
        await tester.tap(find.text('Connect').first);
        await tester.pumpAndSettle();
        await tester.ensureVisible(find.text('Connect simulated account'));
        await tester.tap(find.text('Connect simulated account'));
        await tester.pump(const Duration(milliseconds: 20));
        expect(find.byType(CircularProgressIndicator), findsWidgets);
        await tester.pumpAndSettle();
        expect(find.text('Connection Failed'), findsOneWidget);

        // Fix error and retry -> succeeds
        repo.simulateConnectError = false;
        await tester.ensureVisible(find.text('Connect simulated account'));
        await tester.tap(find.text('Connect simulated account'));
        await tester.pumpAndSettle();
        expect(find.text('Broker Connection Updated'), findsOneWidget);
        expect(find.text('Connected Broker Accounts (1)'), findsOneWidget);
        expect(find.text('Personal Trading'), findsOneWidget);
        expect(find.text('Connected (Simulated)'), findsOneWidget);

        // Simulate session expiry -> Reconnect Required -> Reconnect restores Connected (Simulated)
        await tester.ensureVisible(find.byTooltip('Account options'));
        await tester.tap(find.byTooltip('Account options'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Simulate Session Expiry'));
        await tester.pumpAndSettle();
        expect(find.text('Reconnect Required (Simulated)'), findsOneWidget);
        expect(find.text('Reconnect'), findsOneWidget);

        await tester.ensureVisible(find.text('Reconnect'));
        await tester.tap(find.text('Reconnect'));
        await tester.pumpAndSettle();
        expect(find.text('Connected (Simulated)'), findsOneWidget);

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

  group('Suggestion Broker Selection: 0, 1, Multiple Accounts & Connect-Return Flow', () {
    testWidgets(
      'Accepted suggestion enforces 0-account block, connect-return without auto-execute, 1-account preselect, and multi-account explicit selection before CONFIRM & EXECUTE',
      (WidgetTester tester) async {
        final now = DateTime(2026, 11, 30, 14, 30);
        final orderRepo = MockOrderRepository(clock: () => now);
        const recRepo = MockRecommendationRepository();
        final decisionRepo = LocalSuggestionDecisionRepository(
          persistToStorage: false,
          clock: () => now,
        );
        final brokerRepo = MockBrokerRepository(clock: () => now);
        addTearDown(orderRepo.dispose);
        addTearDown(decisionRepo.dispose);
        addTearDown(brokerRepo.dispose);

        final suggestion = recRepo.getById(101)!;
        final initialExecutions = orderRepo.strategyExecutions.length;

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: RecommendationDetailScreen(
              recommendation: suggestion,
              recommendationRepository: recRepo,
              decisionRepository: decisionRepo,
              brokerRepository: brokerRepo,
              orderRepository: orderRepo,
              clock: () => now,
            ),
          ),
        );
        await tester.pumpAndSettle();

        // Step 1: 0 accounts -> Place All blocked without broker connection
        expect(find.text('No Broker Account Connected'), findsOneWidget);
        final placeAllBtnZero = tester.widget<AppButton>(
          find.widgetWithText(AppButton, 'Place All'),
        );
        expect(placeAllBtnZero.enabled, isFalse);

        // Step 2: Connect 1 account via UI -> return without auto-submitting
        await tester.ensureVisible(find.text('Connect Broker'));
        await tester.tap(find.text('Connect Broker'));
        await tester.pumpAndSettle();
        await tester.ensureVisible(find.text('Connect').first);
        await tester.tap(find.text('Connect').first);
        await tester.pumpAndSettle();
        await tester.ensureVisible(find.text('Connect simulated account'));
        await tester.tap(find.text('Connect simulated account'));
        await tester.pumpAndSettle();
        expect(orderRepo.strategyExecutions.length, initialExecutions);

        await tester.ensureVisible(find.text('Return to Order Review'));
        await tester.tap(find.text('Return to Order Review'));
        await tester.pumpAndSettle();

        // Returned to Recommendation Detail with 1 preselected account, still NO order placed
        expect(find.text('Preselected'), findsOneWidget);
        expect(
          find.text('Zerodha • Personal Trading (ZD-DEMO-101)'),
          findsOneWidget,
        );
        expect(orderRepo.strategyExecutions.length, initialExecutions);

        // Step 3: Multiple accounts -> requires explicit selection
        await brokerRepo.connectAccount(
          brokerCode: 'ZERODHA',
          accountAlias: 'HUF Trading',
          brokerClientId: 'ZD-DEMO-102',
        );
        await tester.pumpAndSettle();

        expect(find.text('Select Broker Account'), findsOneWidget);
        expect(find.text('2 Accounts'), findsOneWidget);

        // Choose second account explicitly
        await tester.ensureVisible(
          find.byType(DropdownButtonFormField<String?>),
        );
        await tester.tap(find.byType(DropdownButtonFormField<String?>));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Zerodha • HUF Trading (ZD-DEMO-102)').last);
        await tester.pumpAndSettle();

        // Connecting a 3rd account must NOT silently switch away from HUF Trading
        await brokerRepo.connectAccount(
          brokerCode: 'ZERODHA',
          accountAlias: 'Long Term',
          brokerClientId: 'ZD-DEMO-103',
        );
        await tester.pumpAndSettle();
        expect(find.text('3 Accounts'), findsOneWidget);

        // Explicit Place All + dialog confirmation submits execution for selected account
        await tester.ensureVisible(find.text('Place All'));
        await tester.tap(find.text('Place All'));
        await tester.pumpAndSettle();

        expect(find.text('Place All Eligible Orders'), findsOneWidget);
        final review = find.byType(AlertDialog);
        expect(
          find.descendant(
            of: review,
            matching: find.textContaining('HUF Trading'),
          ),
          findsOneWidget,
        );
        expect(
          find.descendant(
            of: review,
            matching: find.textContaining('ZD-DEMO-102'),
          ),
          findsNothing,
        );
        expect(orderRepo.strategyExecutions.length, initialExecutions);

        await tester.tap(
          find.descendant(of: review, matching: find.text('Cancel')),
        );
        await tester.pumpAndSettle();
        expect(orderRepo.strategyExecutions.length, initialExecutions);
        await tester.ensureVisible(find.text('Place All'));
        await tester.tap(find.text('Place All'));
        await tester.pumpAndSettle();

        await tester.tap(find.text('Confirm & Place All'));
        await tester.pumpAndSettle();

        expect(orderRepo.strategyExecutions.length, initialExecutions + 1);
        expect(
          orderRepo.strategyExecutions.first.brokerAccountLabel,
          'Zerodha • HUF Trading (ZD-DEMO-102)',
        );
      },
    );
  });

  group('Shell Integration, Themes & Responsive Verification', () {
    testWidgets(
      'Dashboard allows full exploration with 0 brokers, navigates to Account Settings via header menu, and renders all 6 nav items + bell cleanly on Mobile/Tablet/Desktop in Light & Dark themes',
      (WidgetTester tester) async {
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        tester.view.devicePixelRatio = 1.0;

        final brokerRepo = MockBrokerRepository(
          clock: () => DateTime(2026, 11, 30, 10, 0),
        );
        addTearDown(brokerRepo.dispose);

        Widget buildShell(ThemeData theme) => MaterialApp(
          theme: theme,
          home: UserHomeScreen(
            environmentLabel: 'development',
            authService: FakeAuthService(
              initialSession: FakeAuthService.authenticatedSession(),
            ),
            repository: const MockUserDashboardRepository(),
            brokerRepository: brokerRepo,
            clock: () => DateTime(2026, 11, 30, 10, 0),
          ),
        );

        // Mobile 360px Light: Dashboard loads, Drawer omits Account, and header menu opens Account Settings
        tester.view.physicalSize = const Size(360, 780);
        await tester.pumpWidget(buildShell(UserTheme.light));
        await tester.pumpAndSettle();
        expect(find.text('Portfolio Overview'), findsOneWidget);
        expect(find.byTooltip('Notifications'), findsOneWidget);
        expect(find.byTooltip('Account menu'), findsOneWidget);
        expect(tester.takeException(), isNull);

        await tester.tap(find.byTooltip('Open navigation menu'));
        await tester.pumpAndSettle();
        expect(
          find.descendant(
            of: find.byType(Drawer),
            matching: find.text('Account'),
          ),
          findsNothing,
        );
        expect(
          find.descendant(
            of: find.byType(Drawer),
            matching: find.text('Recommendations'),
          ),
          findsOneWidget,
        );
        Navigator.of(tester.element(find.byType(Drawer))).pop();
        await tester.pumpAndSettle();

        await tester.tap(find.byTooltip('Account menu'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Account Settings'));
        await tester.pumpAndSettle();
        expect(find.text('Account & Settings'), findsOneWidget);
        expect(find.text('No Broker Accounts Connected'), findsOneWidget);
        expect(tester.takeException(), isNull);

        // Connect 1 Zerodha account -> Dashboard returns cleanly
        await tester.ensureVisible(find.text('Connect').first);
        await tester.tap(find.text('Connect').first);
        await tester.pumpAndSettle();
        await tester.ensureVisible(find.text('Connect simulated account'));
        await tester.tap(find.text('Connect simulated account'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Dashboard'));
        await tester.pumpAndSettle();
        expect(find.text('Portfolio Overview'), findsOneWidget);
        expect(tester.takeException(), isNull);

        // Mobile navigation keeps Subscription and Help & Support
        await tester.tap(find.text('More'));
        await tester.pumpAndSettle();
        expect(find.text('Watchlist'), findsNothing);
        expect(find.text('Market'), findsNothing);
        expect(find.text('Subscription'), findsOneWidget);
        expect(find.text('Help & Support'), findsOneWidget);
        expect(find.text('Account'), findsNothing);

        Navigator.of(tester.element(find.text('Subscription').last)).pop();
        await tester.pumpAndSettle();

        // Short Tablet 800x600 Dark: 6 nav items in rail (no Account), Account menu navigates to Account Settings
        tester.view.physicalSize = const Size(800, 600);
        await tester.pumpWidget(buildShell(UserTheme.dark));
        await tester.pumpAndSettle();
        expect(find.byType(AppNavigationRailNav), findsOneWidget);
        expect(
          find.descendant(
            of: find.byType(AppNavigationRailNav),
            matching: find.text('Account'),
          ),
          findsNothing,
        );
        expect(
          find.descendant(
            of: find.byType(AppNavigationRailNav),
            matching: find.text('Recommendations'),
          ),
          findsOneWidget,
        );
        await tester.tap(find.byTooltip('Account menu'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Account Settings'));
        await tester.pumpAndSettle();
        expect(find.text('Account & Settings'), findsOneWidget);
        expect(tester.takeException(), isNull);

        // Desktop 1280x900 Dark: sidebar omits Account, Account menu opens Account Settings cleanly
        tester.view.physicalSize = const Size(1280, 900);
        await tester.pumpWidget(buildShell(UserTheme.dark));
        await tester.pumpAndSettle();
        expect(find.byType(AppSidebarNav), findsOneWidget);
        expect(
          find.descendant(
            of: find.byType(AppSidebarNav),
            matching: find.text('Account'),
          ),
          findsNothing,
        );
        await tester.tap(find.byTooltip('Account menu'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Account Settings'));
        await tester.pumpAndSettle();
        expect(find.text('Available Brokers'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );
  });
}
