import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/account/data/broker_repository.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/apps/user/dashboard/data/mock_user_dashboard_repository.dart';
import 'package:wise_investor/apps/user/dashboard/utils/inr_formatter.dart';
import 'package:wise_investor/apps/user/markets/data/market_repository.dart';
import 'package:wise_investor/apps/user/recommendations/data/recommendation_repository.dart';
import 'package:wise_investor/apps/user/recommendations/data/suggestion_decision_repository.dart';
import 'package:wise_investor/apps/user/recommendations/models/recommendation_models.dart';
import 'package:wise_investor/apps/user/recommendations/screens/recommendation_detail_screen.dart';
import 'package:wise_investor/apps/user/recommendations/screens/recommendations_screen.dart';
import 'package:wise_investor/apps/user/recommendations/screens/suggestion_execution_confirmation_screen.dart';
import 'package:wise_investor/apps/user/recommendations/screens/suggestions_workspace.dart';
import 'package:wise_investor/apps/user/screens/user_home_screen.dart';
import 'package:wise_investor/apps/user/shared/broker_boundary.dart';
import 'package:wise_investor/apps/user/trading/data/order_repository.dart';
import 'package:wise_investor/apps/user/trading/models/trading_models.dart';
import 'package:wise_investor/apps/user/trading/screens/orders_and_activity_workspace.dart';
import 'package:wise_investor/apps/user/trading/utils/charges_calculator.dart';
import 'package:wise_investor/apps/user/trading/utils/strategy_payoff_calculator.dart';
import 'package:wise_investor/shared/components/components.dart';

import '../support/fake_auth_service.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('ChargesCalculator & StrategyPayoffCalculator', () {
    test('calculates deterministic equity charges for CNC and MIS', () {
      final cnc = ChargesCalculator.estimateEquity(
        orderValue: 100000,
        side: TradeSide.buy,
        productType: ProductType.cnc,
      );
      expect(cnc.brokerage, 0.0);
      expect(cnc.stt, 100.0);
      expect(cnc.stampDuty, 15.0);
      expect(cnc.totalCharges, greaterThan(115.0));

      final misSell = ChargesCalculator.estimateEquity(
        orderValue: 100000,
        side: TradeSide.sell,
        productType: ProductType.mis,
      );
      expect(misSell.brokerage, 20.0);
      expect(misSell.stt, 25.0);
      expect(misSell.stampDuty, 0.0);
    });

    test('computes bounded payoff for Bull Call Spread and null upside for Long Straddle', () {
      const bullCallSpread = MultiLegStrategyDraft(
        strategyName: 'NIFTY Bull Call Spread',
        description: 'Defined-risk vertical spread',
        underlyingSymbol: 'NIFTY',
        expiryDate: '2026-12-31',
        legs: <StrategyLegDraft>[
          StrategyLegDraft(
            legNumber: 1,
            underlyingSymbol: 'NIFTY',
            tradingSymbol: 'NIFTY26DEC24200CE',
            instrumentName: 'NIFTY 24200 CE',
            exchangeCode: 'NFO',
            side: TradeSide.buy,
            isOption: true,
            optionType: OptionType.ce,
            strikePrice: 24200,
            expiryDate: '2026-12-31',
            lotSize: 75,
            lots: 1,
            orderType: OrderType.limit,
            productType: ProductType.nrml,
            simulatedLtp: 200.0,
            limitPrice: 200.0,
          ),
          StrategyLegDraft(
            legNumber: 2,
            underlyingSymbol: 'NIFTY',
            tradingSymbol: 'NIFTY26DEC24500CE',
            instrumentName: 'NIFTY 24500 CE',
            exchangeCode: 'NFO',
            side: TradeSide.sell,
            isOption: true,
            optionType: OptionType.ce,
            strikePrice: 24500,
            expiryDate: '2026-12-31',
            lotSize: 75,
            lots: 1,
            orderType: OrderType.limit,
            productType: ProductType.nrml,
            simulatedLtp: 80.0,
            limitPrice: 80.0,
          ),
        ],
      );

      final validation = StrategyPayoffCalculator.validate(bullCallSpread);
      expect(validation.isValid, isTrue);

      final spreadAnalysis = StrategyPayoffCalculator.analyze(bullCallSpread);
      expect(spreadAnalysis.isNetDebit, isTrue);
      expect(spreadAnalysis.netPremiumAmount, 9000.0);
      expect(spreadAnalysis.maxLoss, 9000.0);
      expect(spreadAnalysis.maxProfit, 13500.0);
      expect(spreadAnalysis.breakevens, <double>[24320.0]);

      const longStraddle = MultiLegStrategyDraft(
        strategyName: 'NIFTY Long Straddle',
        description: 'Uncapped upside volatility play',
        underlyingSymbol: 'NIFTY',
        expiryDate: '2026-12-31',
        legs: <StrategyLegDraft>[
          StrategyLegDraft(
            legNumber: 1,
            underlyingSymbol: 'NIFTY',
            tradingSymbol: 'NIFTY26DEC24200CE',
            instrumentName: 'NIFTY 24200 CE',
            exchangeCode: 'NFO',
            side: TradeSide.buy,
            isOption: true,
            optionType: OptionType.ce,
            strikePrice: 24200,
            expiryDate: '2026-12-31',
            lotSize: 75,
            lots: 1,
            orderType: OrderType.limit,
            productType: ProductType.nrml,
            simulatedLtp: 180.0,
            limitPrice: 180.0,
          ),
          StrategyLegDraft(
            legNumber: 2,
            underlyingSymbol: 'NIFTY',
            tradingSymbol: 'NIFTY26DEC24200PE',
            instrumentName: 'NIFTY 24200 PE',
            exchangeCode: 'NFO',
            side: TradeSide.buy,
            isOption: true,
            optionType: OptionType.pe,
            strikePrice: 24200,
            expiryDate: '2026-12-31',
            lotSize: 75,
            lots: 1,
            orderType: OrderType.limit,
            productType: ProductType.nrml,
            simulatedLtp: 160.0,
            limitPrice: 160.0,
          ),
        ],
      );

      final straddleAnalysis = StrategyPayoffCalculator.analyze(longStraddle);
      expect(straddleAnalysis.maxProfit, isNull);
      expect(straddleAnalysis.maxLoss, 25500.0);
      expect(straddleAnalysis.breakevens, <double>[23860.0, 24540.0]);

      final opposing = MultiLegStrategyDraft(
        strategyName: 'Invalid Conflict',
        description: '',
        underlyingSymbol: 'NIFTY',
        expiryDate: '2026-12-31',
        legs: <StrategyLegDraft>[
          bullCallSpread.legs.first,
          bullCallSpread.legs.first.copyWith(
            legNumber: 2,
            side: TradeSide.sell,
          ),
        ],
      );
      expect(StrategyPayoffCalculator.validate(opposing).isValid, isFalse);
    });
  });

  group('MockOrderRepository Lifecycle & Consistency', () {
    test('covers all 6 statuses, enforces cancellation eligibility, and keeps Orders/Trades/Activity synced', () {
      final repo = MockOrderRepository(
        clock: () => DateTime(2026, 11, 30, 15, 0),
      );
      addTearDown(repo.dispose);

      final statuses = repo.orders.map((o) => o.status).toSet();
      expect(statuses, containsAll(OrderStatus.values));

      expect(repo.cancelOrder('ORD-DEMO-101'), isFalse);
      expect(repo.cancelOrder('ORD-DEMO-105'), isFalse);
      expect(repo.cancelOrder('ORD-DEMO-106'), isFalse);

      expect(repo.cancelOrder('ORD-DEMO-102'), isTrue);
      expect(
        repo.orders.firstWhere((o) => o.id == 'ORD-DEMO-102').status,
        OrderStatus.cancelled,
      );

      expect(repo.cancelOrder('ORD-DEMO-108'), isTrue);
      final strat = repo.strategyExecutions.firstWhere(
        (s) => s.id == 'STRAT-DEMO-101',
      );
      expect(strat.legs[0].status, StrategyLegStatus.filled);
      expect(strat.legs[1].status, StrategyLegStatus.cancelled);
      expect(strat.status, StrategyExecutionStatus.partiallyExecuted);

      const marketRepo = MockMarketRepository();
      final reliance = marketRepo.findBySymbol('RELIANCE')!;
      final beforeTrades = repo.trades.length;
      final beforeActivities = repo.activities.length;

      final submitted = repo.submitEquityOrder(
        EquityOrderDraft(
          instrument: reliance,
          side: TradeSide.buy,
          exchangeCode: 'NSE',
          orderType: OrderType.limit,
          productType: ProductType.cnc,
          quantity: 3,
          limitPrice: 2948.50,
        ),
      );
      expect(submitted.status, OrderStatus.executed);
      expect(repo.orders.first.id, submitted.id);
      expect(repo.trades.length, beforeTrades + 1);
      expect(repo.activities.length, beforeActivities + 2);
    });
  });

  group('Suggestions Accept/Decline, Final Confirmation & My Trades', () {
    testWidgets(
      'SuggestionsWorkspace hides Accept/Decline on cards, requires Detail review + confirmation before CONFIRM & EXECUTE, and syncs to My Trades',
      (WidgetTester tester) async {
        final now = DateTime(2026, 11, 30, 15, 0);
        final orderRepo = MockOrderRepository(clock: () => now);
        const recRepo = MockRecommendationRepository();
        final decisionRepo = LocalSuggestionDecisionRepository(
          persistToStorage: false,
          clock: () => now,
        );
        final brokerRepo = MockBrokerRepository(
          initialAccounts: <ConnectedBrokerAccount>[
            ConnectedBrokerAccount(
              id: 'BRK-1',
              brokerCode: 'ZERODHA',
              brokerName: 'Zerodha',
              brokerClientId: 'ZD-101',
              accountAlias: 'Primary',
              status: BrokerAccountStatus.connected,
              lastAuthenticatedAt: now,
              lastSyncAt: now,
              isSimulated: true,
            ),
          ],
          clock: () => now,
        );
        addTearDown(orderRepo.dispose);
        addTearDown(decisionRepo.dispose);
        addTearDown(brokerRepo.dispose);

        var switchedToTrades = false;

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: Scaffold(
              body: SingleChildScrollView(
                padding: const EdgeInsets.all(16),
                child: SuggestionsWorkspace(
                  recommendationRepository: recRepo,
                  decisionRepository: decisionRepo,
                  brokerRepository: brokerRepo,
                  orderRepository: orderRepo,
                  onOpenTrades: () => switchedToTrades = true,
                  clock: () => now,
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('Recommendations (6)'), findsOneWidget);
        expect(find.text('View Details'), findsWidgets);
        expect(find.text('Place All'), findsNothing);
        expect(find.text('YES, ACCEPT'), findsNothing);
        expect(find.text('NO, DECLINE'), findsNothing);

        await tester.ensureVisible(
          find.text('NIFTY Range-Bound Bear Call / Put Hedge'),
        );
        await tester.tap(find.text('NIFTY Range-Bound Bear Call / Put Hedge'));
        await tester.pumpAndSettle();

        expect(find.byType(RecommendationDetailScreen), findsOneWidget);
        expect(find.text('Research Brief'), findsOneWidget);
        expect(
          tester.getTopLeft(find.text('Research Brief')).dy,
          lessThan(tester.getTopLeft(find.text('Strategy Legs (2)')).dy),
        );
        expect(find.text('Strategy Legs (2)'), findsOneWidget);
        expect(find.text('Place All'), findsOneWidget);
        expect(find.text('Close'), findsOneWidget);

        await tester.ensureVisible(find.text('Place All'));
        await tester.tap(find.text('Place All'));
        await tester.pumpAndSettle();
        expect(
          find.descendant(
            of: find.byType(AlertDialog),
            matching: find.text('Selected broker account'),
          ),
          findsOneWidget,
        );
        expect(
          find.descendant(
            of: find.byType(AlertDialog),
            matching: find.text('Strategy estimate'),
          ),
          findsOneWidget,
        );
        expect(find.text('Place All Eligible Orders'), findsOneWidget);
        for (final label in ['Entry Range', 'Take Profit', 'Stop Loss']) {
          expect(
            find.descendant(
              of: find.byType(AlertDialog),
              matching: find.text(label),
            ),
            findsNWidgets(2),
          );
        }
        expect(find.textContaining('Entry orders only.'), findsOneWidget);
        await tester.tap(find.text('Confirm & Place All'));
        await tester.pumpAndSettle();

        expect(orderRepo.strategyExecutions.length, 2);
        await tester.ensureVisible(find.text('View in My Trades'));
        await tester.tap(find.text('View in My Trades'));
        await tester.pumpAndSettle();
        expect(switchedToTrades, isTrue);
      },
    );

    testWidgets(
      'Close dismisses recommendation detail without placing orders or changing recommendation status',
      (WidgetTester tester) async {
        final now = DateTime(2026, 11, 30, 15, 0);
        const recRepo = MockRecommendationRepository();
        final decisionRepo = LocalSuggestionDecisionRepository(
          persistToStorage: false,
          clock: () => now,
        );
        final orderRepo = MockOrderRepository(clock: () => now);
        final primaryAccount = ConnectedBrokerAccount(
          id: 'zd-1',
          brokerCode: 'ZERODHA',
          brokerName: 'Zerodha',
          brokerClientId: 'ZD-1',
          accountAlias: 'Primary',
          status: BrokerAccountStatus.connected,
          lastAuthenticatedAt: now,
          lastSyncAt: now,
          isSimulated: true,
        );
        final brokerRepo = MockBrokerRepository(
          initialAccounts: <ConnectedBrokerAccount>[primaryAccount],
          clock: () => now,
        );
        addTearDown(decisionRepo.dispose);
        addTearDown(orderRepo.dispose);
        addTearDown(brokerRepo.dispose);

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: Scaffold(
              body: SingleChildScrollView(
                padding: const EdgeInsets.all(16),
                child: SuggestionsWorkspace(
                  recommendationRepository: recRepo,
                  decisionRepository: decisionRepo,
                  brokerRepository: brokerRepo,
                  orderRepository: orderRepo,
                  clock: () => now,
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        await tester.ensureVisible(
          find.text('Large-Cap Energy & Retail Momentum Idea'),
        );
        await tester.tap(find.text('Large-Cap Energy & Retail Momentum Idea'));
        await tester.pumpAndSettle();

        await tester.ensureVisible(find.text('Close'));
        await tester.tap(find.text('Close'));
        await tester.pumpAndSettle();

        expect(find.byType(RecommendationDetailScreen), findsNothing);
        expect(orderRepo.strategyExecutions.length, 1);
        expect(decisionRepo.decisionFor(101), isNull);
        expect(
          find.text('Large-Cap Energy & Retail Momentum Idea'),
          findsOneWidget,
        );
      },
    );

    testWidgets(
      'Equity recommendations display share quantity without lot labels while Options keep lots',
      (WidgetTester tester) async {
        final now = DateTime(2026, 11, 30, 15, 0);
        const recRepo = MockRecommendationRepository();
        final decisionRepo = LocalSuggestionDecisionRepository(
          persistToStorage: false,
          clock: () => now,
        );
        final orderRepo = MockOrderRepository(clock: () => now);
        final primaryAccount = ConnectedBrokerAccount(
          id: 'zd-1',
          brokerCode: 'ZERODHA',
          brokerName: 'Zerodha',
          brokerClientId: 'ZD-1',
          accountAlias: 'Primary',
          status: BrokerAccountStatus.connected,
          lastAuthenticatedAt: now,
          lastSyncAt: now,
          isSimulated: true,
        );
        final brokerRepo = MockBrokerRepository(
          initialAccounts: <ConnectedBrokerAccount>[primaryAccount],
          clock: () => now,
        );
        addTearDown(decisionRepo.dispose);
        addTearDown(orderRepo.dispose);
        addTearDown(brokerRepo.dispose);

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: Scaffold(
              body: SingleChildScrollView(
                padding: const EdgeInsets.all(16),
                child: SuggestionsWorkspace(
                  recommendationRepository: recRepo,
                  decisionRepository: decisionRepo,
                  brokerRepository: brokerRepo,
                  orderRepository: orderRepo,
                  clock: () => now,
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        // Equity recommendation should show Qty 10 without lots or "units".
        await tester.ensureVisible(
          find.text('Large-Cap Energy & Retail Momentum Idea'),
        );
        await tester.tap(find.text('Large-Cap Energy & Retail Momentum Idea'));
        await tester.pumpAndSettle();

        expect(find.byType(RecommendationDetailScreen), findsOneWidget);
        expect(find.text('NSE • CNC • Qty 10'), findsOneWidget);
        expect(find.textContaining('Lot 1'), findsNothing);
        expect(find.textContaining('(Lot'), findsNothing);
        expect(find.textContaining('units'), findsNothing);

        // Standalone confirmation screen for Equity uses Quantity without lot labels.
        await tester.pumpWidget(
          MaterialApp(
            key: const ValueKey<String>('equity-confirm'),
            theme: UserTheme.light,
            home: SuggestionExecutionConfirmationScreen(
              recommendation: recRepo.getById(101)!,
              selectedAccount: primaryAccount,
              orderRepository: orderRepo,
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('Quantity'), findsOneWidget);
        expect(find.text('Leg #1: Qty 10'), findsOneWidget);
        expect(find.text('NSE • CNC • Qty 10'), findsOneWidget);
        expect(find.textContaining('(Lot'), findsNothing);

        // Options recommendation continues showing lot metadata.
        await tester.pumpWidget(
          MaterialApp(
            key: const ValueKey<String>('options-detail'),
            theme: UserTheme.light,
            home: Scaffold(
              body: SingleChildScrollView(
                padding: const EdgeInsets.all(16),
                child: SuggestionsWorkspace(
                  recommendationRepository: recRepo,
                  decisionRepository: decisionRepo,
                  brokerRepository: brokerRepo,
                  orderRepository: orderRepo,
                  clock: () => now,
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        await tester.ensureVisible(
          find.text('NIFTY Bull Call Spread Strategy'),
        );
        await tester.tap(find.text('NIFTY Bull Call Spread Strategy'));
        await tester.pumpAndSettle();

        expect(find.byType(RecommendationDetailScreen), findsOneWidget);
        expect(
          find.text(
            'NFO • NRML • Qty 1 lots (Lot 75) • CE 24200 • Exp 2026-12-31',
          ),
          findsOneWidget,
        );
        expect(find.textContaining('Qty 1 lots (Lot 75)'), findsNWidgets(2));
      },
    );

    testWidgets(
      'Entry Window timestamps format in 24-hour IST regardless of local timezone',
      (WidgetTester tester) async {
        final startUtc = DateTime.utc(2026, 12, 10, 14, 10);
        final endUtc = DateTime.utc(2026, 12, 10, 18, 15);
        expect(
          InrFormatter.formatIstTimestamp(startUtc),
          '10 Dec 2026, 19:40 IST',
        );
        expect(
          InrFormatter.formatIstTimestamp(endUtc),
          '10 Dec 2026, 23:45 IST',
        );

        final baseRec = const MockRecommendationRepository().getById(101)!;
        final istRec = WiseRecommendation(
          id: baseRec.id,
          recommendationCode: baseRec.recommendationCode,
          title: baseRec.title,
          description: baseRec.description,
          rationale: baseRec.rationale,
          strategyType: baseRec.strategyType,
          category: baseRec.category,
          underlyingSymbol: baseRec.underlyingSymbol,
          exchangeCode: baseRec.exchangeCode,
          riskLevel: baseRec.riskLevel,
          validity: baseRec.validity,
          status: baseRec.status,
          publishedAt: baseRec.publishedAt,
          entryStart: startUtc,
          entryEnd: endUtc,
          legs: baseRec.legs,
        );

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: RecommendationDetailScreen(
              recommendation: istRec,
              clock: () => DateTime.utc(2026, 12, 10, 15, 0),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(
          find.text('10 Dec 2026, 19:40 IST – 10 Dec 2026, 23:45 IST'),
          findsOneWidget,
        );
      },
    );

    testWidgets(
      'OrdersAndActivityWorkspace (My Trades) filters by Active, Completed, Failed / Rejected, Trade History, and cancels open order',
      (WidgetTester tester) async {
        final now = DateTime(2026, 11, 30, 15, 0);
        final orderRepo = MockOrderRepository(clock: () => now);
        addTearDown(orderRepo.dispose);

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: Scaffold(
              body: SingleChildScrollView(
                padding: const EdgeInsets.all(16),
                child: OrdersAndActivityWorkspace(
                  orderRepository: orderRepo,
                  clock: () => now,
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('Recommendation Executions (1)'), findsOneWidget);
        expect(find.text('Broker Orders (8)'), findsOneWidget);
        expect(find.text('Trade History & Executed Fills (3)'), findsOneWidget);

        Finder bySemantics(String label) => find.byWidgetPredicate(
          (w) => w is Semantics && w.properties.label == label,
        );

        final failedTab = bySemantics('Filter My Trades by Failed / Rejected');
        await tester.ensureVisible(failedTab);
        await tester.tap(failedTab);
        await tester.pumpAndSettle();
        expect(find.text('Broker Orders (2)'), findsOneWidget);
        expect(find.text('SBIN'), findsOneWidget);

        await tester.ensureVisible(find.text('SBIN'));
        await tester.tap(find.text('SBIN'));
        await tester.pumpAndSettle();
        expect(find.text('Rejection / Failure Reason'), findsOneWidget);
        expect(find.text('Cancel Order'), findsNothing);
        await tester.tap(find.text('Close'));
        await tester.pumpAndSettle();

        final activeTab = bySemantics('Filter My Trades by Active');
        await tester.ensureVisible(activeTab);
        await tester.tap(activeTab);
        await tester.pumpAndSettle();
        expect(find.text('Broker Orders (4)'), findsOneWidget);
        await tester.ensureVisible(find.text('RELIANCE').first);
        await tester.tap(find.text('RELIANCE').first);
        await tester.pumpAndSettle();
        expect(find.text('Cancel Order'), findsOneWidget);
        await tester.tap(find.text('Cancel Order'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Close'));
        await tester.pumpAndSettle();

        expect(find.text('Broker Orders (3)'), findsOneWidget);

        final historyTab = bySemantics('Filter My Trades by Trade History');
        await tester.ensureVisible(historyTab);
        await tester.tap(historyTab);
        await tester.pumpAndSettle();
        expect(find.text('Trade History & Executed Fills (3)'), findsOneWidget);
        expect(find.text('Broker Orders (3)'), findsNothing);
      },
    );
  });

  group('6-Destination Navigation & Dark Theme', () {
    testWidgets(
      'Dashboard Latest Suggestions opens detail and renders all 6 destinations in tablet rail and dark theme without errors',
      (WidgetTester tester) async {
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        tester.view.devicePixelRatio = 1.0;
        tester.view.physicalSize = const Size(1280, 900);

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.dark,
            home: UserHomeScreen(
              environmentLabel: 'development',
              authService: FakeAuthService(
                initialSession: FakeAuthService.authenticatedSession(),
              ),
              repository: const MockUserDashboardRepository(),
              recommendationRepository: const MockRecommendationRepository(),
              clock: () => DateTime(2026, 11, 30, 10, 0),
            ),
          ),
        );
        await tester.pumpAndSettle();

        for (final label in const <String>[
          'Dashboard',
          'Recommendations',
          'Strategies',
          'My Trades',
          'Subscription',
          'Help & Support',
        ]) {
          expect(find.text(label), findsWidgets);
        }
        expect(find.text('Trade'), findsNothing);

        await tester.ensureVisible(
          find.text('NIFTY Bull Call Spread Strategy'),
        );
        await tester.tap(find.text('NIFTY Bull Call Spread Strategy'));
        await tester.pumpAndSettle();

        expect(find.text('Strategy Legs (2)'), findsOneWidget);
        expect(find.text('Place All'), findsOneWidget);
        expect(find.text('Close'), findsOneWidget);
        expect(find.text('YES, ACCEPT'), findsNothing);
        expect(find.text('NO, DECLINE'), findsNothing);
        expect(tester.takeException(), isNull);
      },
    );

    test(
      'MockRecommendationRepository filters by instrument and strategy',
      () async {
        const recRepo = MockRecommendationRepository();
        final all = await recRepo.fetchRecommendations();
        expect(all.length, 6);
        expect(recRepo.forInstrument('RELIANCE'), isNotEmpty);
        expect(recRepo.forStrategies(), isNotEmpty);
        expect(recRepo.getById(102)?.isMultiLegStrategy, isTrue);
      },
    );

    testWidgets(
      'renders all 6 destinations in tablet rail and dark theme without errors',
      (WidgetTester tester) async {
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        tester.view.devicePixelRatio = 1.0;
        tester.view.physicalSize = const Size(800, 900);

        final orderRepo = MockOrderRepository(
          clock: () => DateTime(2026, 11, 30, 10, 0),
        );
        addTearDown(orderRepo.dispose);

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.dark,
            home: UserHomeScreen(
              environmentLabel: 'development',
              repository: const MockUserDashboardRepository(),
              orderRepository: orderRepo,
              recommendationRepository: const MockRecommendationRepository(),
              clock: () => DateTime(2026, 11, 30, 10, 0),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.byType(AppNavigationRailNav), findsOneWidget);

        await tester.tap(
          find.descendant(
            of: find.byType(AppNavigationRailNav),
            matching: find.text('Recommendations'),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('Recommendations (6)'), findsOneWidget);

        await tester.tap(
          find.descendant(
            of: find.byType(AppNavigationRailNav),
            matching: find.text('My Trades'),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('Broker Orders (8)'), findsOneWidget);

        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'SuggestionsWorkspace uses a stable 4-column wide desktop grid and adapts to smaller screens',
      (WidgetTester tester) async {
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        tester.view.devicePixelRatio = 1.0;

        final now = DateTime(2026, 11, 30, 10, 0);
        final recRepo = _MixedAccessRecommendationRepository();

        final title1 = find.text('Large-Cap Energy & Retail Momentum Idea');
        final title2 = find.text('NIFTY Bull Call Spread Strategy');
        final title3 = find.text('IT Services Swing Accumulation');
        final title4 = find.text('NIFTY Range-Bound Bear Call / Put Hedge');

        Widget buildStandalone() => MaterialApp(
          theme: UserTheme.light,
          home: RecommendationsScreen(
            recommendationRepository: recRepo,
            clock: () => now,
          ),
        );

        // 1440px Desktop -> 4 columns
        tester.view.physicalSize = const Size(1440, 900);
        await tester.pumpWidget(buildStandalone());
        await tester.pumpAndSettle();
        expect(find.text('FREE'), findsWidgets);
        expect(find.text('PREMIUM'), findsWidgets);
        expect(
          tester.getTopLeft(title1).dy,
          closeTo(tester.getTopLeft(title2).dy, 2.0),
        );
        expect(
          tester.getTopLeft(title2).dy,
          closeTo(tester.getTopLeft(title3).dy, 2.0),
        );
        expect(
          tester.getTopLeft(title4).dy,
          closeTo(tester.getTopLeft(title1).dy, 2.0),
        );
        expect(tester.takeException(), isNull);

        // A single search result must retain its original column width.
        Finder card(Finder title) =>
            find.ancestor(of: title, matching: find.byType(InkWell)).first;
        final fullRowWidth = tester.getSize(card(title4)).width;
        await tester.enterText(find.byType(TextField).first, 'REC-DEMO-104');
        await tester.pumpAndSettle();
        expect(title1, findsNothing);
        expect(tester.getSize(card(title4)).width, closeTo(fullRowWidth, 0.01));
        await tester.enterText(find.byType(TextField).first, '');
        await tester.pumpAndSettle();

        // 1920px desktop -> full workspace width and four columns.
        tester.view.physicalSize = const Size(1920, 1080);
        await tester.pumpWidget(buildStandalone());
        await tester.pumpAndSettle();
        expect(
          tester.getTopLeft(title4).dy,
          closeTo(tester.getTopLeft(title1).dy, 2),
        );
        expect(
          tester.getSize(find.byType(SuggestionsWorkspace)).width,
          greaterThan(1800),
        );
        expect(tester.takeException(), isNull);

        // 1024px Desktop inside UserHomeScreen (240px sidebar) -> 3 columns
        tester.view.physicalSize = const Size(1024, 900);
        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: UserHomeScreen(
              environmentLabel: 'development',
              authService: FakeAuthService(
                initialSession: FakeAuthService.authenticatedSession(),
              ),
              repository: const MockUserDashboardRepository(),
              recommendationRepository: recRepo,
              clock: () => now,
            ),
          ),
        );
        await tester.pumpAndSettle();
        await tester.tap(
          find.descendant(
            of: find.byType(AppSidebarNav),
            matching: find.text('Recommendations'),
          ),
        );
        await tester.pumpAndSettle();
        expect(
          tester.getTopLeft(title1).dy,
          closeTo(tester.getTopLeft(title2).dy, 2.0),
        );
        expect(
          tester.getTopLeft(title2).dy,
          closeTo(tester.getTopLeft(title3).dy, 2.0),
        );
        expect(
          tester.getTopLeft(title4).dy,
          greaterThan(tester.getTopLeft(title1).dy),
        );
        expect(tester.takeException(), isNull);

        // Check the partial row and four-column layout in the actual sidebar.
        expect(
          tester.getSize(card(title4)).width,
          closeTo(tester.getSize(card(title1)).width, 0.01),
        );
        tester.view.physicalSize = const Size(1536, 900);
        await tester.pumpAndSettle();
        expect(
          tester.getTopLeft(title4).dy,
          closeTo(tester.getTopLeft(title1).dy, 2),
        );
        expect(tester.takeException(), isNull);

        // 768px Tablet -> 2 columns
        tester.view.physicalSize = const Size(768, 900);
        await tester.pumpWidget(buildStandalone());
        await tester.pumpAndSettle();
        expect(
          tester.getTopLeft(title1).dy,
          closeTo(tester.getTopLeft(title2).dy, 2.0),
        );
        expect(
          tester.getTopLeft(title3).dy,
          greaterThan(tester.getTopLeft(title1).dy),
        );
        expect(tester.takeException(), isNull);

        // 600px Tablet -> 2 columns
        tester.view.physicalSize = const Size(600, 900);
        await tester.pumpWidget(buildStandalone());
        await tester.pumpAndSettle();
        expect(
          tester.getTopLeft(title1).dy,
          closeTo(tester.getTopLeft(title2).dy, 2.0),
        );
        expect(
          tester.getTopLeft(title3).dy,
          greaterThan(tester.getTopLeft(title1).dy),
        );
        expect(tester.takeException(), isNull);

        // 360px Mobile -> 1 column
        tester.view.physicalSize = const Size(360, 780);
        await tester.pumpWidget(buildStandalone());
        await tester.pumpAndSettle();
        expect(
          tester.getTopLeft(title2).dy,
          greaterThan(tester.getTopLeft(title1).dy),
        );
        expect(tester.takeException(), isNull);
      },
    );
  });
}

class _MixedAccessRecommendationRepository implements RecommendationRepository {
  final MockRecommendationRepository _inner =
      const MockRecommendationRepository();

  List<WiseRecommendation> _withPremium(List<WiseRecommendation> items) {
    return [
      for (var i = 0; i < items.length; i++)
        if (i == 1)
          WiseRecommendation(
            id: items[i].id,
            recommendationCode: items[i].recommendationCode,
            title: items[i].title,
            description: items[i].description,
            rationale: items[i].rationale,
            strategyType: items[i].strategyType,
            category: items[i].category,
            underlyingSymbol: items[i].underlyingSymbol,
            exchangeCode: items[i].exchangeCode,
            riskLevel: items[i].riskLevel,
            validity: items[i].validity,
            status: items[i].status,
            publishedAt: items[i].publishedAt,
            legs: items[i].legs,
            isLocked: true,
            isSimulatedDemo: items[i].isSimulatedDemo,
          )
        else
          items[i],
    ];
  }

  @override
  Future<WiseRecommendation?> fetchById(int id) async => getById(id);

  @override
  Future<List<WiseRecommendation>> fetchRecommendations() async =>
      _withPremium(await _inner.fetchRecommendations());

  @override
  List<WiseRecommendation> forInstrument(String symbol) =>
      _withPremium(_inner.forInstrument(symbol));

  @override
  List<WiseRecommendation> forStrategies() =>
      _withPremium(_inner.forStrategies());

  @override
  WiseRecommendation? getById(int id) =>
      _withPremium(_inner.getInitialRecommendations())
          .where((item) => item.id == id)
          .firstOrNull;

  @override
  List<WiseRecommendation> getInitialRecommendations() =>
      _withPremium(_inner.getInitialRecommendations());
}
