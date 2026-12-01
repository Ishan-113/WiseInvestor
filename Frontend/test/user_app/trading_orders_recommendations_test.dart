import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/apps/user/markets/data/market_repository.dart';
import 'package:wise_investor/apps/user/recommendations/data/recommendation_repository.dart';
import 'package:wise_investor/apps/user/screens/user_home_screen.dart';
import 'package:wise_investor/apps/user/shared/broker_boundary.dart';
import 'package:wise_investor/apps/user/trading/data/order_repository.dart';
import 'package:wise_investor/apps/user/trading/models/trading_models.dart';
import 'package:wise_investor/apps/user/trading/screens/orders_and_activity_workspace.dart';
import 'package:wise_investor/apps/user/trading/screens/trade_workspace.dart';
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
      // Net debit = (200 - 80) * 75 = 9000; width = 300 * 75 = 22500 -> maxProfit = 13500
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

      // Reject opposing identical contracts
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

      // Cannot cancel Executed, Rejected, or Cancelled orders
      expect(repo.cancelOrder('ORD-DEMO-101'), isFalse);
      expect(repo.cancelOrder('ORD-DEMO-105'), isFalse);
      expect(repo.cancelOrder('ORD-DEMO-106'), isFalse);

      // Can cancel Open order
      expect(repo.cancelOrder('ORD-DEMO-102'), isTrue);
      expect(
        repo.orders.firstWhere((o) => o.id == 'ORD-DEMO-102').status,
        OrderStatus.cancelled,
      );

      // Cancelling open leg 2 of seeded partial strategy updates leg 2 without altering filled leg 1
      expect(repo.cancelOrder('ORD-DEMO-108'), isTrue);
      final strat = repo.strategyExecutions.firstWhere(
        (s) => s.id == 'STRAT-DEMO-101',
      );
      expect(strat.legs[0].status, StrategyLegStatus.filled);
      expect(strat.legs[1].status, StrategyLegStatus.cancelled);
      expect(strat.status, StrategyExecutionStatus.partiallyExecuted);

      // Submitting an equity order adds to orders, trades, and activities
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

  group('TradeWorkspace & OrdersAndActivityWorkspace Flows', () {
    testWidgets(
      'validates equity order, submits demo order, and syncs to Order Management',
      (WidgetTester tester) async {
        const marketRepo = MockMarketRepository();
        final orderRepo = MockOrderRepository(
          clock: () => DateTime(2026, 11, 30, 15, 0),
        );
        const recRepo = MockRecommendationRepository();
        const broker = SimulatedBrokerGateway();
        addTearDown(orderRepo.dispose);

        var switchedToOrders = false;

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
                  brokerGateway: broker,
                  onSelectRecommendation: (_) {},
                  onViewOrders: () => switchedToOrders = true,
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        // Invalid quantity 0 shows error
        await tester.enterText(find.byType(TextField).first, '0');
        await tester.ensureVisible(find.text('Review Buy Order'));
        await tester.tap(find.text('Review Buy Order'));
        await tester.pumpAndSettle();
        expect(find.text('Enter a valid positive quantity.'), findsOneWidget);

        // Switch to Limit order with invalid tick price (2948.53)
        await tester.ensureVisible(find.text('Limit'));
        await tester.tap(find.text('Limit'));
        await tester.pumpAndSettle();
        await tester.enterText(find.byType(TextField).first, '4');
        await tester.enterText(find.byType(TextField).at(1), '2948.53');
        await tester.ensureVisible(find.text('Review Buy Order'));
        await tester.tap(find.text('Review Buy Order'));
        await tester.pumpAndSettle();
        expect(
          find.textContaining('multiple of ₹0.05 tick size'),
          findsOneWidget,
        );

        // Fix limit price to valid tick & submit
        await tester.enterText(find.byType(TextField).at(1), '2948.50');
        await tester.ensureVisible(find.text('Review Buy Order'));
        await tester.tap(find.text('Review Buy Order'));
        await tester.pumpAndSettle();

        expect(find.text('Review Demonstration Order'), findsOneWidget);
        expect(
          find.text('SIMULATION ONLY — NOT SENT TO BROKER'),
          findsOneWidget,
        );

        await tester.tap(find.text('Submit Demo Order'));
        await tester.pumpAndSettle();

        expect(find.text('DEMONSTRATION ORDER'), findsOneWidget);
        expect(
          find.textContaining('NOT sent to a broker or executed'),
          findsOneWidget,
        );
        expect(orderRepo.orders.first.quantity, 4);

        await tester.ensureVisible(
          find.text('View in Order Management & Activity'),
        );
        await tester.tap(find.text('View in Order Management & Activity'));
        await tester.pumpAndSettle();
        expect(switchedToOrders, isTrue);
      },
    );

    testWidgets(
      'builds multi-leg strategy, checks validation, and separates strategy vs leg status',
      (WidgetTester tester) async {
        const marketRepo = MockMarketRepository();
        final orderRepo = MockOrderRepository(
          clock: () => DateTime(2026, 11, 30, 15, 0),
        );
        const recRepo = MockRecommendationRepository();
        const broker = SimulatedBrokerGateway();
        addTearDown(orderRepo.dispose);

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
                  brokerGateway: broker,
                  initialTab: TradeModeTab.strategy,
                  onSelectRecommendation: (_) {},
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('Multi-Leg Strategy Builder'), findsOneWidget);
        expect(find.text('Strategy Legs (2)'), findsOneWidget);

        // Switch preset to Long Straddle (uncapped upside)
        await tester.tap(find.text('Long Straddle'));
        await tester.pumpAndSettle();
        expect(find.text('Unbounded / Not capped'), findsOneWidget);

        // Remove 1 leg to verify validation guard (< 2 legs)
        final removeLeg2 = find.byTooltip('Remove leg 2');
        await tester.ensureVisible(removeLeg2);
        await tester.tap(removeLeg2);
        await tester.pumpAndSettle();
        await tester.ensureVisible(find.text('Review Strategy'));
        await tester.tap(find.text('Review Strategy'));
        await tester.pumpAndSettle();
        expect(find.text('Strategy Validation Issues'), findsOneWidget);

        // Add leg back and switch to Bull Call Spread
        await tester.ensureVisible(find.text('Bull Call Spread'));
        await tester.tap(find.text('Bull Call Spread'));
        await tester.pumpAndSettle();

        // Select Partially Filled outcome so leg 1 is Filled and leg 2 is Open
        await tester.ensureVisible(find.text('Simulated Executed'));
        await tester.tap(find.text('Simulated Executed'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Simulated Partial Fill').last);
        await tester.pumpAndSettle();

        await tester.ensureVisible(find.text('Review Strategy'));
        await tester.tap(find.text('Review Strategy'));
        await tester.pumpAndSettle();

        expect(find.text('SIMULATED STRATEGY SUBMISSION ONLY'), findsOneWidget);
        await tester.tap(find.text('Submit Simulated Strategy'));
        await tester.pumpAndSettle();

        expect(find.text('DEMONSTRATION STRATEGY'), findsOneWidget);
        expect(find.text('Strategy: Partially executed'), findsOneWidget);
        expect(find.text('Leg #1 (BUY): Filled'), findsOneWidget);
        expect(find.text('Leg #2 (SELL): Open'), findsOneWidget);
      },
    );

    testWidgets(
      'OrdersAndActivityWorkspace filters by status & date, cancels eligible order, and separates sections',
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

        expect(find.text('Orders (8)'), findsOneWidget);
        expect(find.text('Multi-Leg Strategy Executions (1)'), findsOneWidget);
        expect(find.text('Executed Trades (3)'), findsOneWidget);
        expect(find.text('Account Activity & Ledger (5)'), findsOneWidget);

        Finder bySemantics(String label) => find.byWidgetPredicate(
          (w) => w is Semantics && w.properties.label == label,
        );

        // Filter by Rejected status
        final rejectedFilter = bySemantics('Filter orders by Rejected');
        await tester.ensureVisible(rejectedFilter);
        await tester.tap(rejectedFilter);
        await tester.pumpAndSettle();
        expect(find.text('Orders (1)'), findsOneWidget);
        expect(find.text('SBIN'), findsOneWidget);

        // Open Rejected order detail and confirm Cancel button is NOT shown
        await tester.ensureVisible(find.text('SBIN'));
        await tester.tap(find.text('SBIN'));
        await tester.pumpAndSettle();
        expect(find.text('Rejection Reason (Simulated)'), findsOneWidget);
        expect(find.text('Cancel Demo Order'), findsNothing);
        await tester.tap(find.text('Close'));
        await tester.pumpAndSettle();

        // Filter by Open and cancel RELIANCE via detail modal
        final openFilter = bySemantics('Filter orders by Open');
        await tester.ensureVisible(openFilter);
        await tester.tap(openFilter);
        await tester.pumpAndSettle();
        expect(find.text('Orders (2)'), findsOneWidget);
        await tester.ensureVisible(find.text('RELIANCE').first);
        await tester.tap(find.text('RELIANCE').first);
        await tester.pumpAndSettle();
        expect(find.text('Cancel Demo Order'), findsOneWidget);
        await tester.tap(find.text('Cancel Demo Order'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Close'));
        await tester.pumpAndSettle();

        // RELIANCE moved out of Open filter
        expect(find.text('Orders (1)'), findsOneWidget);

        // Date filter: All Statuses + Today excludes 8-day-old HDFCBANK
        final allStatusesFilter = bySemantics('Filter orders by All Statuses');
        await tester.ensureVisible(allStatusesFilter);
        await tester.tap(allStatusesFilter);
        await tester.pumpAndSettle();
        final todayFilter = bySemantics('Filter orders by Today');
        await tester.ensureVisible(todayFilter);
        await tester.tap(todayFilter);
        await tester.pumpAndSettle();
        expect(find.text('HDFCBANK'), findsNothing);

        // Account Activity category filter: Dividend shows ITC Ltd.
        final dividendFilter = bySemantics(
          'Filter account activity by Dividend',
        );
        await tester.ensureVisible(dividendFilter);
        await tester.tap(dividendFilter);
        await tester.pumpAndSettle();
        expect(find.text('ITC Ltd.'), findsOneWidget);
      },
    );
  });

  group('Recommendations, 6-Destination Navigation & Dark Theme', () {
    testWidgets(
      'Dashboard recommendation preview opens detail and loads strategy into Trade',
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
              clock: () => DateTime(2026, 11, 30, 10, 0),
            ),
          ),
        );
        await tester.pumpAndSettle();

        // Sidebar displays all 6 required destinations
        for (final label in const <String>[
          'Dashboard',
          'Allocation',
          'Markets',
          'Watchlist',
          'Trade',
          'Activity',
        ]) {
          expect(find.text(label), findsWidgets);
        }

        // Filter Dashboard Recommendations to Multi-Leg and open NIFTY Bull Call Spread
        final multiLegChip = find.byWidgetPredicate(
          (w) =>
              w is Semantics &&
              w.properties.label == 'Filter recommendations by Multi-Leg',
        );
        await tester.ensureVisible(multiLegChip);
        await tester.tap(multiLegChip);
        await tester.pumpAndSettle();

        await tester.ensureVisible(
          find.text('NIFTY Bull Call Spread Strategy'),
        );
        await tester.tap(find.text('NIFTY Bull Call Spread Strategy'));
        await tester.pumpAndSettle();

        expect(
          find.text('DEMO RESEARCH SAMPLE — NOT LIVE ADVISORY'),
          findsOneWidget,
        );
        expect(find.text('Recommended Legs (2)'), findsOneWidget);

        await tester.ensureVisible(
          find.text('Load Strategy Draft in Trade (Demo)'),
        );
        await tester.tap(find.text('Load Strategy Draft in Trade (Demo)'));
        await tester.pumpAndSettle();

        expect(find.text('Multi-Leg Strategy Builder'), findsOneWidget);
        expect(find.textContaining('NIFTY Bull Call Spread'), findsWidgets);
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

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.dark,
            home: UserHomeScreen(
              environmentLabel: 'development',
              clock: () => DateTime(2026, 11, 30, 10, 0),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.byType(AppNavigationRailNav), findsOneWidget);

        await tester.tap(
          find.descendant(
            of: find.byType(AppNavigationRailNav),
            matching: find.text('Markets'),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('Market Discovery'), findsOneWidget);

        await tester.tap(
          find.descendant(
            of: find.byType(AppNavigationRailNav),
            matching: find.text('Trade'),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('Equity Order Ticket'), findsOneWidget);

        await tester.tap(
          find.descendant(
            of: find.byType(AppNavigationRailNav),
            matching: find.text('Activity'),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('Orders (8)'), findsOneWidget);

        expect(tester.takeException(), isNull);
      },
    );
  });
}
