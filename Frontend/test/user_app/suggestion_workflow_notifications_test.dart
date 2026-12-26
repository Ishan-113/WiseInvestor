import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/account/data/broker_repository.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/apps/user/dashboard/data/mock_user_dashboard_repository.dart';
import 'package:wise_investor/apps/user/notifications/data/notification_repository.dart';
import 'package:wise_investor/apps/user/notifications/models/notification_models.dart';
import 'package:wise_investor/apps/user/notifications/screens/notifications_screen.dart';
import 'package:wise_investor/apps/user/notifications/widgets/notification_preferences_card.dart';
import 'package:wise_investor/apps/user/recommendations/data/recommendation_repository.dart';
import 'package:wise_investor/apps/user/recommendations/data/suggestion_decision_repository.dart';
import 'package:wise_investor/apps/user/recommendations/models/recommendation_models.dart';
import 'package:wise_investor/apps/user/recommendations/screens/recommendation_detail_screen.dart';
import 'package:wise_investor/apps/user/recommendations/screens/suggestion_execution_confirmation_screen.dart';
import 'package:wise_investor/apps/user/screens/user_home_screen.dart';
import 'package:wise_investor/apps/user/shared/broker_boundary.dart';
import 'package:wise_investor/apps/user/trading/data/order_repository.dart';
import 'package:wise_investor/apps/user/trading/models/trading_models.dart';
import 'package:wise_investor/shared/components/components.dart';

import '../support/fake_auth_service.dart';

class _SpyOrderRepository extends OrderRepository {
  _SpyOrderRepository({
    List<SimulatedStrategyExecution> executions =
        const <SimulatedStrategyExecution>[],
    this.nextExecutionResult,
  }) : _executions = List<SimulatedStrategyExecution>.of(executions);

  final List<SimulatedStrategyExecution> _executions;
  SimulatedStrategyExecution? nextExecutionResult;
  final List<String> reconciledExecutionIds = <String>[];
  void replaceFailure(SimulatedStrategyExecution execution) {
    _executions[0] = execution;
    notifyListeners();
  }

  int executeCalls = 0;
  (int?, String?)? queuedAmo;

  @override
  List<SimulatedOrderRecord> get orders => const <SimulatedOrderRecord>[];

  @override
  List<SimulatedStrategyExecution> get strategyExecutions =>
      List<SimulatedStrategyExecution>.unmodifiable(_executions);

  @override
  List<SimulatedTradeRecord> get trades => const <SimulatedTradeRecord>[];

  @override
  List<AccountActivityRecord> get activities => const <AccountActivityRecord>[];

  @override
  bool cancelOrder(String orderId) => false;

  @override
  SimulatedOrderRecord submitEquityOrder(
    EquityOrderDraft draft, {
    OrderSimulationOutcome simulation = OrderSimulationOutcome.executed,
  }) {
    throw UnimplementedError();
  }

  @override
  SimulatedStrategyExecution submitStrategyOrder(
    MultiLegStrategyDraft draft, {
    OrderSimulationOutcome simulation = OrderSimulationOutcome.executed,
  }) {
    throw UnimplementedError();
  }

  @override
  Future<SimulatedStrategyExecution?> reconcileExecution(
    String executionId,
  ) async {
    reconciledExecutionIds.add(executionId);
    notifyListeners();
    for (final exec in _executions) {
      if (exec.id == executionId) return exec;
    }
    return null;
  }

  @override
  Future<SimulatedStrategyExecution> executeRecommendation({
    required int recommendationId,
    required String executionMode,
    String? brokerAccountId,
    String? brokerAccountLabel,
    String? brokerName,
    String? recommendationCode,
    int? recommendationVersion,
    String? strategyName,
    String? underlyingSymbol,
    String? expiryDate,
    int lots = 1,
    String? idempotencyKey,
    int? amoLegNumber,
    String? amoLimitPrice,
    Map<int, String>? limitPrices,
  }) async {
    executeCalls++;
    queuedAmo = (amoLegNumber, amoLimitPrice);
    final result =
        nextExecutionResult ??
        SimulatedStrategyExecution(
          id: 'EXE-SPY-$executeCalls',
          executionCode: 'EXE-SPY-$executeCalls',
          strategyName: strategyName ?? 'Test Strategy',
          description: 'Executed via spy',
          underlyingSymbol: underlyingSymbol ?? 'NIFTY',
          expiryDate: expiryDate ?? '2026-12-31',
          status: StrategyExecutionStatus.completed,
          legs: const <StrategyOrderLegRecord>[],
          netPremiumAmount: 0,
          isNetDebit: true,
          estimatedCharges: const OrderChargesEstimate(
            brokerage: 0,
            exchangeCharges: 0,
            stt: 0,
            stampDuty: 0,
            sebiCharges: 0,
            gst: 0,
          ),
          initiatedAt: DateTime(2026, 12, 3, 11, 0),
          recommendationId: recommendationId,
          recommendationCode: recommendationCode,
          recommendationVersion: recommendationVersion,
          brokerAccountId: brokerAccountId,
          brokerName: brokerName,
          brokerAccountLabel: brokerAccountLabel,
        );
    _executions.insert(0, result);
    notifyListeners();
    return result;
  }
}

WiseRecommendation _sampleSuggestion({
  int id = 501,
  int version = 1,
  double strike = 24500,
  bool equity = false,
}) {
  return WiseRecommendation(
    id: id,
    recommendationCode: 'REC-TEST-$id',
    title: 'NIFTY Weekly Call Spread',
    description: 'Defined-risk bullish option spread.',
    rationale: 'Favorable risk-reward above key support.',
    strategyType: RecommendationStrategyType.bullish,
    category: equity
        ? RecommendationCategory.equity
        : RecommendationCategory.options,
    underlyingSymbol: equity ? 'TEST' : 'NIFTY',
    exchangeCode: equity ? 'NSE' : 'NFO',
    riskLevel: RecommendationRiskLevel.medium,
    validity: RecommendationValidity.positional,
    status: RecommendationStatus.published,
    publishedAt: DateTime(2026, 11, 29, 9, 30),
    entryEnd: DateTime(2026, 12, 30, 15, 30),
    expiryDate: '2026-12-31',
    entryZoneMin: 95,
    entryZoneMax: 115,
    targetValue: 185,
    stopLossValue: 65,
    estimatedCapital: 42000,
    riskNotes: 'Strict stop-loss at closing basis.',
    legs: <RecommendationLegModel>[
      RecommendationLegModel(
        legNumber: 1,
        tradingSymbol: 'NIFTY26DEC${strike.toInt()}CE',
        instrumentName: 'NIFTY ${strike.toInt()} Call',
        exchangeCode: 'NFO',
        transactionType: 'BUY',
        productType: equity ? 'CNC' : 'NRML',
        quantityType: 'LOTS',
        recommendedQuantity: 1,
        lotSize: 75,
        optionType: 'CE',
        strikePrice: strike,
        expiryDate: '2026-12-31',
        entryPriceMin: 95,
        entryPriceMax: 115,
        targetPrice: 185,
        stopLossPrice: 65,
      ),
    ],
    version: version,
  );
}

ConnectedBrokerAccount _account({
  required String id,
  required String alias,
  required String clientId,
  bool supportsAmo = false,
}) {
  return ConnectedBrokerAccount(
    id: id,
    brokerCode: 'ZERODHA',
    brokerName: 'Zerodha',
    brokerClientId: clientId,
    supportsAmo: supportsAmo,
    accountAlias: alias,
    status: BrokerAccountStatus.connected,
    lastAuthenticatedAt: DateTime(2026, 11, 30, 9, 0),
    lastSyncAt: DateTime(2026, 11, 30, 9, 5),
    isSimulated: true,
    availableDemoMargin: 250000,
  );
}

Widget _wrapApp(Widget child) {
  return MaterialApp(theme: UserTheme.light, home: child);
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  testWidgets('AMO confirmation sends explicit limit only after review', (
    tester,
  ) async {
    final orderRepo = _SpyOrderRepository();
    addTearDown(orderRepo.dispose);
    final account = _account(
      id: '100',
      alias: 'Test',
      clientId: 'MOCK',
      supportsAmo: true,
    );
    await tester.pumpWidget(
      _wrapApp(
        SuggestionExecutionConfirmationScreen(
          recommendation: _sampleSuggestion(equity: true),
          selectedAccount: account,
          orderRepository: orderRepo,
        ),
      ),
    );
    await tester.pumpAndSettle();
    final picker = find.text('After Market Order (AMO)');
    await tester.ensureVisible(picker);
    await tester.tap(picker);
    await tester.pumpAndSettle();
    final button = find.text('CONFIRM & QUEUE AMO');
    await tester.ensureVisible(button);
    await tester.tap(button);
    expect(orderRepo.executeCalls, 0);
    final field = find.widgetWithText(TextField, 'Limit price (₹)');
    await tester.ensureVisible(field);
    await tester.enterText(field, '100.25');
    await tester.pumpAndSettle();
    await tester.ensureVisible(button);
    await tester.tap(button);
    await tester.pumpAndSettle();
    expect(orderRepo.executeCalls, 1);
    expect(orderRepo.queuedAmo, (1, '100.25'));
  });

  group('Notifications Center & Account Preferences', () {
    testWidgets(
      'header bell badge, category filtering, mark read, deep navigation, preferences & help support work end-to-end',
      (tester) async {
        await tester.binding.setSurfaceSize(const Size(1280, 900));
        addTearDown(() => tester.binding.setSurfaceSize(null));

        DateTime clock() => DateTime(2026, 11, 30, 12, 0);
        final notifications = <AppNotificationItem>[
          AppNotificationItem(
            id: 1,
            notificationType: 'NEW_SUGGESTION',
            title: 'New Bull Call Spread Published',
            body: 'Review REC-DEMO-102 details before deciding.',
            payload: const <String, dynamic>{'recommendation_id': 102},
            createdAt: DateTime(2026, 11, 30, 10, 16),
            isDemo: true,
          ),
          AppNotificationItem(
            id: 2,
            notificationType: 'EXECUTION_STATUS',
            title: 'Order Fill Update',
            body: 'Review fill details in My Trades.',
            payload: const <String, dynamic>{'execution_id': 'EXE-DEMO-1'},
            createdAt: DateTime(2026, 11, 29, 14, 10),
            isDemo: true,
          ),
          AppNotificationItem(
            id: 3,
            notificationType: 'BROKER_SESSION',
            title: 'Broker Session Notice',
            body: 'Verify your Zerodha Kite session in Account.',
            payload: const <String, dynamic>{},
            createdAt: DateTime(2026, 11, 28, 9, 0),
            isDemo: true,
          ),
        ];

        final notificationRepo = MockNotificationRepository(
          clock: clock,
          initialNotifications: notifications,
        );
        addTearDown(notificationRepo.dispose);

        final brokerRepo = MockBrokerRepository(clock: clock);
        addTearDown(brokerRepo.dispose);
        final orderRepo = MockOrderRepository(clock: clock);
        addTearDown(orderRepo.dispose);
        final decisionRepo = LocalSuggestionDecisionRepository(
          persistToStorage: false,
          clock: clock,
        );
        addTearDown(decisionRepo.dispose);

        await tester.pumpWidget(
          _wrapApp(
            UserHomeScreen(
              environmentLabel: 'TEST',
              authService: FakeAuthService(
                initialSession: FakeAuthService.authenticatedSession(),
              ),
              repository: const MockUserDashboardRepository(),
              orderRepository: orderRepo,
              recommendationRepository: const MockRecommendationRepository(),
              decisionRepository: decisionRepo,
              notificationRepository: notificationRepo,
              brokerRepository: brokerRepo,
              clock: clock,
            ),
          ),
        );
        await tester.pumpAndSettle();

        // Top-right Notification Bell displays 3 unread notifications.
        final bellFinder = find.bySemanticsLabel('Notifications, 3 unread');
        expect(bellFinder, findsOneWidget);

        await tester.tap(bellFinder);
        await tester.pumpAndSettle();

        expect(find.byType(NotificationsScreen), findsOneWidget);
        expect(find.text('All (3)'), findsOneWidget);
        expect(find.text('Recommendations (1)'), findsOneWidget);
        expect(find.text('Trades (1)'), findsOneWidget);
        expect(find.text('Account (1)'), findsOneWidget);

        // Filter to Trades and tap Open My Trades -> navigates to My Trades.
        await tester.tap(find.text('Trades (1)'));
        await tester.pumpAndSettle();
        expect(find.text('Order Fill Update'), findsOneWidget);
        expect(find.text('New Bull Call Spread Published'), findsNothing);

        await tester.tap(find.text('Open My Trades'));
        await tester.pumpAndSettle();
        expect(find.byType(NotificationsScreen), findsNothing);
        expect(find.text('My Trades'), findsWidgets);
        expect(find.text('Simulated'), findsOneWidget);
        // Notification #2 was marked read on tap -> 2 unread left.
        expect(
          find.bySemanticsLabel('Notifications, 2 unread'),
          findsOneWidget,
        );

        // Open Notifications again -> tap Suggestion notification -> pushes RecommendationDetailScreen.
        await tester.tap(find.bySemanticsLabel('Notifications, 2 unread'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Recommendations (1)'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Open Recommendation'));
        await tester.pumpAndSettle();

        expect(find.byType(RecommendationDetailScreen), findsOneWidget);
        expect(find.text('NIFTY Bull Call Spread Strategy'), findsWidgets);
        await tester.pageBack();
        await tester.pumpAndSettle();

        // Open Notifications -> Account notification -> navigates to Account & Settings.
        await tester.tap(find.bySemanticsLabel('Notifications, 1 unread'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Account (1)'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Open Account'));
        await tester.pumpAndSettle();

        expect(find.text('Account & Settings'), findsOneWidget);
        expect(find.bySemanticsLabel('Notifications'), findsOneWidget);

        // Verify NotificationPreferencesCard & HelpSupportSection in Account.
        final prefsCard = find.byType(NotificationPreferencesCard);
        await tester.ensureVisible(prefsCard);
        await tester.pumpAndSettle();
        expect(find.text('Notification Settings'), findsOneWidget);
        expect(find.text('New Recommendations'), findsOneWidget);

        final firstSwitch = find
            .descendant(of: prefsCard, matching: find.byType(AppSwitch))
            .first;
        await tester.ensureVisible(firstSwitch);
        await tester.pumpAndSettle();
        await tester.tap(firstSwitch);
        await tester.pumpAndSettle();
        expect(
          notificationRepo.isPreferenceEnabled(
            NotificationPreferenceChannel.inApp,
            'NEW_SUGGESTION',
          ),
          isFalse,
        );

        final helpNav = find.descendant(
          of: find.byType(AppSidebarNav),
          matching: find.text('Help & Support'),
        );
        await tester.tap(helpNav);
        await tester.pumpAndSettle();
        expect(find.text('Help & Support'), findsWidgets);
        expect(
          find.text('Accepting never places an order until Final Confirmation'),
          findsOneWidget,
        );
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets('Mark All Read marks visible category notifications read', (
      tester,
    ) async {
      final repo = MockNotificationRepository(
        clock: () => DateTime(2026, 12, 3, 10, 0),
      );
      addTearDown(repo.dispose);

      await tester.pumpWidget(
        _wrapApp(NotificationsScreen(notificationRepository: repo)),
      );
      await tester.pumpAndSettle();

      expect(repo.unreadCount, 2);
      await tester.tap(find.text('Mark All Read'));
      await tester.pumpAndSettle();

      expect(repo.unreadCount, 0);
      expect(find.text('Mark All Read'), findsNothing);
      expect(tester.takeException(), isNull);
    });
  });

  group('Suggestion Lifecycle & Execution Guards', () {
    testWidgets(
      'requires renewed acceptance when accepted v1 suggestion is updated to v2',
      (tester) async {
        final now = DateTime(2026, 12, 1, 10, 0);
        final v1 = _sampleSuggestion(id: 601, version: 1, strike: 24500);
        final v2 = _sampleSuggestion(id: 601, version: 2, strike: 24600);

        final decisionRepo = LocalSuggestionDecisionRepository(
          persistToStorage: false,
          clock: () => now,
        );
        addTearDown(decisionRepo.dispose);
        await decisionRepo.acceptSuggestion(v1);

        final brokerRepo = MockBrokerRepository(
          initialAccounts: <ConnectedBrokerAccount>[
            _account(id: '101', alias: 'Primary', clientId: 'ZD-101'),
          ],
        );
        addTearDown(brokerRepo.dispose);

        final orderRepo = _SpyOrderRepository();
        addTearDown(orderRepo.dispose);

        await tester.pumpWidget(
          _wrapApp(
            RecommendationDetailScreen(
              recommendation: v2,
              decisionRepository: decisionRepo,
              brokerRepository: brokerRepo,
              orderRepository: orderRepo,
              clock: () => now,
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(
          find.text('Recommendation Updated by Research Desk'),
          findsOneWidget,
        );
        expect(find.text('Updated'), findsWidgets);
        expect(find.text('Place All'), findsOneWidget);
        expect(find.text('Close'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'blocks duplicate execution across all connected broker accounts',
      (tester) async {
        final now = DateTime(2026, 12, 1, 10, 0);
        final suggestion = _sampleSuggestion(id: 602, version: 1);

        final decisionRepo = LocalSuggestionDecisionRepository(
          persistToStorage: false,
          clock: () => now,
        );
        addTearDown(decisionRepo.dispose);

        // Two broker accounts connected: 101 and 102.
        final brokerRepo = MockBrokerRepository(
          initialAccounts: <ConnectedBrokerAccount>[
            _account(id: '101', alias: 'Primary', clientId: 'ZD-101'),
            _account(id: '102', alias: 'HUF Account', clientId: 'ZD-102'),
          ],
        );
        addTearDown(brokerRepo.dispose);

        // Suggestion was already executed on Account 101.
        final orderRepo = _SpyOrderRepository(
          executions: <SimulatedStrategyExecution>[
            SimulatedStrategyExecution(
              id: 'EXE-LOCKED-602',
              executionCode: 'EXE-LOCKED-602',
              strategyName: suggestion.title,
              description: 'Already submitted on Account 101',
              underlyingSymbol: 'NIFTY',
              expiryDate: suggestion.expiryDate ?? '2026-12-31',
              status: StrategyExecutionStatus.submitted,
              legs: const <StrategyOrderLegRecord>[],
              netPremiumAmount: 7500,
              isNetDebit: true,
              estimatedCharges: const OrderChargesEstimate(
                brokerage: 20,
                exchangeCharges: 2,
                stt: 0,
                stampDuty: 1,
                sebiCharges: 0,
                gst: 4,
              ),
              initiatedAt: DateTime(2026, 12, 1, 9, 45),
              recommendationId: 602,
              brokerAccountId: '101',
            ),
          ],
        );
        addTearDown(orderRepo.dispose);

        await tester.pumpWidget(
          _wrapApp(
            RecommendationDetailScreen(
              recommendation: suggestion,
              decisionRepository: decisionRepo,
              brokerRepository: brokerRepo,
              orderRepository: orderRepo,
              clock: () => now,
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('Already Executed'), findsOneWidget);
        expect(
          find.textContaining('across all connected broker accounts'),
          findsOneWidget,
        );
        expect(find.text('Place All'), findsNothing);
        expect(find.text('Close'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'gates retry behind Verify Broker Order Status reconciliation when prior execution failed',
      (tester) async {
        final now = DateTime(2026, 12, 1, 10, 0);
        final suggestion = _sampleSuggestion(id: 603, version: 1);

        final decisionRepo = LocalSuggestionDecisionRepository(
          persistToStorage: false,
          clock: () => now,
        );
        addTearDown(decisionRepo.dispose);

        final brokerRepo = MockBrokerRepository(
          initialAccounts: <ConnectedBrokerAccount>[
            _account(id: '101', alias: 'Primary', clientId: 'ZD-101'),
          ],
        );
        addTearDown(brokerRepo.dispose);

        SimulatedStrategyExecution attempt(String id, [StrategyExecutionStatus status = StrategyExecutionStatus.failed]) => SimulatedStrategyExecution(
              id: id,
              executionCode: id,
              strategyName: suggestion.title,
              description: 'Prior failed attempt',
              underlyingSymbol: 'NIFTY',
              expiryDate: suggestion.expiryDate ?? '2026-12-31',
              status: status,
              legs: const <StrategyOrderLegRecord>[],
              netPremiumAmount: 7500,
              isNetDebit: true,
              estimatedCharges: const OrderChargesEstimate(
                brokerage: 0,
                exchangeCharges: 0,
                stt: 0,
                stampDuty: 0,
                sebiCharges: 0,
                gst: 0,
              ),
              initiatedAt: DateTime(2026, 12, 1, 9, 40),
              recommendationId: 603,
              brokerAccountId: '101',
            );
        final orderRepo = _SpyOrderRepository(executions: [attempt('EXE-FAIL-603')]);
        addTearDown(orderRepo.dispose);

        await tester.pumpWidget(
          _wrapApp(
            RecommendationDetailScreen(
              recommendation: suggestion,
              decisionRepository: decisionRepo,
              brokerRepository: brokerRepo,
              orderRepository: orderRepo,
              clock: () => now,
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('Prior Execution Failed / Rejected'), findsOneWidget);

        final placeAllBtnFinder = find.widgetWithText(AppButton, 'Place All');
        await tester.ensureVisible(placeAllBtnFinder);
        await tester.pumpAndSettle();
        expect(tester.widget<AppButton>(placeAllBtnFinder).enabled, isFalse);

        final verifyBtnFinder = find.text('Verify Broker Order Status');
        await tester.ensureVisible(verifyBtnFinder);
        await tester.pumpAndSettle();
        await tester.tap(verifyBtnFinder);
        await tester.pumpAndSettle();

        expect(orderRepo.reconciledExecutionIds, <String>['EXE-FAIL-603']);
        expect(find.text('Prior Execution Failed / Rejected'), findsNothing);
        expect(tester.widget<AppButton>(placeAllBtnFinder).enabled, isTrue);
        Future<void> confirmReview({SimulatedStrategyExecution? intervening}) async {
          await tester.ensureVisible(placeAllBtnFinder);
          await tester.pumpAndSettle();
          await tester.tap(placeAllBtnFinder);
          await tester.pumpAndSettle();
          final confirm = find.text('Confirm & Place All');
          expect(confirm, findsOneWidget);
          if (intervening != null) orderRepo.replaceFailure(intervening);
          await tester.pumpAndSettle();
          await tester.ensureVisible(confirm);
          await tester.tap(confirm);
          await tester.pumpAndSettle();
        }

        await confirmReview(intervening: attempt('EXE-FAIL-NEW'));
        expect(orderRepo.executeCalls, 0);
        expect(verifyBtnFinder, findsOneWidget);
        expect(tester.widget<AppButton>(placeAllBtnFinder).enabled, isFalse);
        await tester.ensureVisible(verifyBtnFinder);
        await tester.pumpAndSettle();
        await tester.tap(verifyBtnFinder);
        await tester.pumpAndSettle();
        expect(orderRepo.reconciledExecutionIds.last, 'EXE-FAIL-NEW');
        await confirmReview(intervening: attempt('EXE-PENDING', StrategyExecutionStatus.pending));
        expect(orderRepo.executeCalls, 0);
        orderRepo.replaceFailure(attempt('EXE-FAIL-NEW'));
        await tester.pumpAndSettle();
        await confirmReview();
        expect(orderRepo.executeCalls, 1);
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'displays Partially Executed — Action May Be Needed banner and leg statuses after partial fill',
      (tester) async {
        final suggestion = _sampleSuggestion(id: 604, version: 1);
        final account = _account(
          id: '101',
          alias: 'Primary',
          clientId: 'ZD-101',
        );
        final orderRepo = _SpyOrderRepository(
          nextExecutionResult: SimulatedStrategyExecution(
            id: 'EXE-PARTIAL-604',
            executionCode: 'EXE-PARTIAL-604',
            strategyName: suggestion.title,
            description: 'Partial strategy fill',
            underlyingSymbol: 'NIFTY',
            expiryDate: suggestion.expiryDate ?? '2026-12-31',
            status: StrategyExecutionStatus.partiallyExecuted,
            legs: const <StrategyOrderLegRecord>[
              StrategyOrderLegRecord(
                legNumber: 1,
                tradingSymbol: 'NIFTY26DEC24500CE',
                instrumentName: 'NIFTY 24500 Call',
                exchangeCode: 'NFO',
                side: TradeSide.buy,
                orderType: OrderType.limit,
                productType: ProductType.nrml,
                requestedQuantity: 75,
                filledQuantity: 75,
                averageFillPrice: 105.0,
                status: StrategyLegStatus.filled,
                linkedOrderId: 'ORD-PARTIAL-1',
              ),
              StrategyOrderLegRecord(
                legNumber: 2,
                tradingSymbol: 'NIFTY26DEC24800CE',
                instrumentName: 'NIFTY 24800 Call',
                exchangeCode: 'NFO',
                side: TradeSide.sell,
                orderType: OrderType.limit,
                productType: ProductType.nrml,
                requestedQuantity: 75,
                filledQuantity: 0,
                averageFillPrice: 0,
                status: StrategyLegStatus.open,
                linkedOrderId: 'ORD-PARTIAL-2',
              ),
            ],
            netPremiumAmount: 7875,
            isNetDebit: true,
            estimatedCharges: const OrderChargesEstimate(
              brokerage: 20,
              exchangeCharges: 2,
              stt: 0,
              stampDuty: 1,
              sebiCharges: 0,
              gst: 4,
            ),
            initiatedAt: DateTime(2026, 12, 1, 10, 15),
            recommendationId: 604,
            brokerAccountId: account.id,
          ),
        );
        addTearDown(orderRepo.dispose);

        await tester.pumpWidget(
          _wrapApp(
            SuggestionExecutionConfirmationScreen(
              recommendation: suggestion,
              selectedAccount: account,
              orderRepository: orderRepo,
            ),
          ),
        );
        await tester.pumpAndSettle();

        final confirmBtn = find.text('CONFIRM & EXECUTE');
        await tester.ensureVisible(confirmBtn);
        await tester.pumpAndSettle();
        await tester.tap(confirmBtn);
        await tester.pumpAndSettle();

        expect(orderRepo.executeCalls, 1);
        expect(
          find.text('Partially Executed — Action May Be Needed'),
          findsOneWidget,
        );
        expect(find.text('Execution Record: EXE-PARTIAL-604'), findsOneWidget);
        expect(find.text('Partially executed'), findsOneWidget);
        expect(find.text('Filled'), findsOneWidget);
        expect(find.text('Open'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );
  });
}
