import 'package:flutter/foundation.dart';

import '../../recommendations/data/recommendation_repository.dart';
import '../models/trading_models.dart';
import '../utils/charges_calculator.dart';

/// Shared session repository abstraction for Equity Orders, Multi-leg Strategy
/// Executions, Trades, and Account Activity.
///
/// Future Backend Integration Boundary:
/// - `GET /api/v1/orders/` -> [orders]
/// - `POST /api/v1/orders/<id>/cancel/` -> [cancelOrder]
/// - `GET /api/v1/executions/` -> [strategyExecutions]
/// - `POST /api/v1/recommendations/<id>/execute/` -> strategy execution hook
/// - Note: Standalone equity/custom strategy placement and unified SIP/dividend
///   ledger endpoints do not yet exist on Backend (documented in final report).
abstract class OrderRepository extends ChangeNotifier {
  List<SimulatedOrderRecord> get orders;

  List<SimulatedStrategyExecution> get strategyExecutions;

  List<SimulatedTradeRecord> get trades;

  List<AccountActivityRecord> get activities;

  bool get isSimulatedMode => false;

  bool get supportsAdHocOrderPlacement => true;

  bool get supportsActivityLedger => true;

  bool get isLoading => false;

  String? get errorMessage => null;

  Future<void> refresh() async {}

  void clearError() {}

  SimulatedOrderRecord submitEquityOrder(
    EquityOrderDraft draft, {
    OrderSimulationOutcome simulation = OrderSimulationOutcome.executed,
  });

  SimulatedStrategyExecution submitStrategyOrder(
    MultiLegStrategyDraft draft, {
    OrderSimulationOutcome simulation = OrderSimulationOutcome.executed,
  });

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
  }) {
    throw UnsupportedError(
      'Backend recommendation execution is not supported by this repository.',
    );
  }

  bool cancelOrder(String orderId);

  Future<bool> cancelOrderAsync(String orderId) async => cancelOrder(orderId);

  Future<SimulatedStrategyExecution?> reconcileExecution(
    String executionId,
  ) async => null;
}

/// Deterministic in-memory session repository shared across Trade, Order
/// Management, and Activity screens so simulated actions stay synchronized.
class MockOrderRepository extends OrderRepository {
  MockOrderRepository({DateTime Function()? clock})
    : _clock = clock ?? DateTime.now {
    _seedInitialData();
  }

  @override
  bool get isSimulatedMode => true;

  final DateTime Function() _clock;

  final List<SimulatedOrderRecord> _orders = <SimulatedOrderRecord>[];
  final List<SimulatedStrategyExecution> _strategyExecutions =
      <SimulatedStrategyExecution>[];
  final List<SimulatedTradeRecord> _trades = <SimulatedTradeRecord>[];
  final List<AccountActivityRecord> _activities = <AccountActivityRecord>[];
  int _sequence = 200;

  @override
  List<SimulatedOrderRecord> get orders =>
      List<SimulatedOrderRecord>.unmodifiable(_orders);

  @override
  List<SimulatedStrategyExecution> get strategyExecutions =>
      List<SimulatedStrategyExecution>.unmodifiable(_strategyExecutions);

  @override
  List<SimulatedTradeRecord> get trades =>
      List<SimulatedTradeRecord>.unmodifiable(_trades);

  @override
  List<AccountActivityRecord> get activities =>
      List<AccountActivityRecord>.unmodifiable(_activities);

  String _nextId(String prefix) {
    _sequence++;
    return '$prefix-$_sequence';
  }

  void _seedInitialData() {
    final baseTime = DateTime(2026, 11, 30, 14, 45);

    // Seed covering all 6 statuses: Open, Pending, Partially filled, Executed, Rejected, Cancelled
    const tcsCharges = OrderChargesEstimate(
      brokerage: 0,
      exchangeCharges: 0.80,
      stt: 24.67,
      stampDuty: 3.70,
      sebiCharges: 0.02,
      gst: 0.15,
    );

    final executedEquity = SimulatedOrderRecord(
      id: 'ORD-DEMO-101',
      orderReference: 'DEMO-ORD-2026-101',
      tradingSymbol: 'TCS',
      isDemo: true,
      instrumentName: 'Tata Consultancy Services Ltd.',
      exchangeCode: 'NSE',
      side: TradeSide.buy,
      orderType: OrderType.limit,
      productType: ProductType.cnc,
      quantity: 6,
      executedQuantity: 6,
      orderPrice: 4112.00,
      averageExecutionPrice: 4112.00,
      status: OrderStatus.executed,
      submittedAt: baseTime.subtract(const Duration(days: 6, hours: 3)),
      updatedAt: baseTime.subtract(
        const Duration(days: 6, hours: 2, minutes: 58),
      ),
      estimatedCharges: tcsCharges,
    );

    const relianceCharges = OrderChargesEstimate(
      brokerage: 0,
      exchangeCharges: 0.96,
      stt: 29.49,
      stampDuty: 4.42,
      sebiCharges: 0.03,
      gst: 0.18,
    );

    final openEquity = SimulatedOrderRecord(
      id: 'ORD-DEMO-102',
      orderReference: 'DEMO-ORD-2026-102',
      tradingSymbol: 'RELIANCE',
      isDemo: true,
      instrumentName: 'Reliance Industries Ltd.',
      exchangeCode: 'NSE',
      side: TradeSide.buy,
      orderType: OrderType.limit,
      productType: ProductType.cnc,
      quantity: 10,
      executedQuantity: 0,
      orderPrice: 2910.00,
      status: OrderStatus.open,
      submittedAt: baseTime.subtract(const Duration(hours: 2)),
      updatedAt: baseTime.subtract(const Duration(hours: 2)),
      estimatedCharges: relianceCharges,
    );

    const infyCharges = OrderChargesEstimate(
      brokerage: 20.0,
      exchangeCharges: 0.61,
      stt: 0.0,
      stampDuty: 0.56,
      sebiCharges: 0.02,
      gst: 3.71,
    );

    final partialEquity = SimulatedOrderRecord(
      id: 'ORD-DEMO-103',
      orderReference: 'DEMO-ORD-2026-103',
      tradingSymbol: 'INFY',
      isDemo: true,
      instrumentName: 'Infosys Ltd.',
      exchangeCode: 'NSE',
      side: TradeSide.buy,
      orderType: OrderType.limit,
      productType: ProductType.mis,
      quantity: 20,
      executedQuantity: 10,
      orderPrice: 1858.00,
      averageExecutionPrice: 1858.00,
      status: OrderStatus.partiallyFilled,
      submittedAt: baseTime.subtract(const Duration(hours: 1, minutes: 15)),
      updatedAt: baseTime.subtract(const Duration(minutes: 50)),
      estimatedCharges: infyCharges,
    );

    final pendingEquity = SimulatedOrderRecord(
      id: 'ORD-DEMO-104',
      orderReference: 'DEMO-ORD-2026-104',
      tradingSymbol: 'ICICIBANK',
      isDemo: true,
      instrumentName: 'ICICI Bank Ltd.',
      exchangeCode: 'NSE',
      side: TradeSide.sell,
      orderType: OrderType.sl,
      productType: ProductType.mis,
      quantity: 15,
      executedQuantity: 0,
      orderPrice: 1280.00,
      triggerPrice: 1282.50,
      status: OrderStatus.pending,
      submittedAt: baseTime.subtract(const Duration(minutes: 25)),
      updatedAt: baseTime.subtract(const Duration(minutes: 25)),
      estimatedCharges: ChargesCalculator.estimateEquity(
        orderValue: 15 * 1280.00,
        side: TradeSide.sell,
        productType: ProductType.mis,
      ),
    );

    final rejectedEquity = SimulatedOrderRecord(
      id: 'ORD-DEMO-105',
      orderReference: 'DEMO-ORD-2026-105',
      tradingSymbol: 'SBIN',
      isDemo: true,
      instrumentName: 'State Bank of India',
      exchangeCode: 'NSE',
      side: TradeSide.buy,
      orderType: OrderType.market,
      productType: ProductType.cnc,
      quantity: 1000,
      executedQuantity: 0,
      status: OrderStatus.rejected,
      rejectionReason: 'Simulated RMS check: estimated order value exceeds demonstration margin limit.',
      submittedAt: baseTime.subtract(const Duration(days: 2, hours: 1)),
      updatedAt: baseTime.subtract(const Duration(days: 2, hours: 1)),
      estimatedCharges: ChargesCalculator.estimateEquity(
        orderValue: 1000 * 822.35,
        side: TradeSide.buy,
        productType: ProductType.cnc,
      ),
    );

    final cancelledEquity = SimulatedOrderRecord(
      id: 'ORD-DEMO-106',
      orderReference: 'DEMO-ORD-2026-106',
      tradingSymbol: 'HDFCBANK',
      isDemo: true,
      instrumentName: 'HDFC Bank Ltd.',
      exchangeCode: 'BSE',
      side: TradeSide.sell,
      orderType: OrderType.limit,
      productType: ProductType.cnc,
      quantity: 10,
      executedQuantity: 0,
      orderPrice: 1750.00,
      status: OrderStatus.cancelled,
      submittedAt: baseTime.subtract(const Duration(days: 8, hours: 4)),
      updatedAt: baseTime.subtract(const Duration(days: 8, hours: 3)),
      estimatedCharges: ChargesCalculator.estimateEquity(
        orderValue: 10 * 1750.00,
        side: TradeSide.sell,
        productType: ProductType.cnc,
      ),
    );

    // Seed a multi-leg strategy execution with separate overall vs individual leg statuses
    const strategyId = 'STRAT-DEMO-101';
    final leg1Order = SimulatedOrderRecord(
      id: 'ORD-DEMO-107',
      orderReference: 'DEMO-LEG-101-1',
      tradingSymbol: 'NIFTY26DEC24200CE',
      isDemo: true,
      instrumentName: 'NIFTY Dec 24200 Call',
      exchangeCode: 'NFO',
      side: TradeSide.buy,
      orderType: OrderType.limit,
      productType: ProductType.nrml,
      quantity: 75,
      executedQuantity: 75,
      orderPrice: 248.50,
      averageExecutionPrice: 248.50,
      status: OrderStatus.executed,
      submittedAt: baseTime.subtract(const Duration(hours: 3)),
      updatedAt: baseTime.subtract(const Duration(hours: 2, minutes: 58)),
      estimatedCharges: const OrderChargesEstimate(
        brokerage: 20.0,
        exchangeCharges: 9.32,
        stt: 0.0,
        stampDuty: 0.56,
        sebiCharges: 0.02,
        gst: 5.28,
      ),
      strategyExecutionId: strategyId,
      legNumber: 1,
    );

    final leg2Order = SimulatedOrderRecord(
      id: 'ORD-DEMO-108',
      orderReference: 'DEMO-LEG-101-2',
      tradingSymbol: 'NIFTY26DEC24500CE',
      isDemo: true,
      instrumentName: 'NIFTY Dec 24500 Call',
      exchangeCode: 'NFO',
      side: TradeSide.sell,
      orderType: OrderType.limit,
      productType: ProductType.nrml,
      quantity: 75,
      executedQuantity: 0,
      orderPrice: 126.00,
      status: OrderStatus.open,
      submittedAt: baseTime.subtract(const Duration(hours: 3)),
      updatedAt: baseTime.subtract(const Duration(hours: 3)),
      estimatedCharges: const OrderChargesEstimate(
        brokerage: 20.0,
        exchangeCharges: 4.73,
        stt: 5.91,
        stampDuty: 0.0,
        sebiCharges: 0.01,
        gst: 4.45,
      ),
      strategyExecutionId: strategyId,
      legNumber: 2,
    );

    final seededStrategy = SimulatedStrategyExecution(
      id: strategyId,
      isDemo: true,
      executionCode: 'EXE-DEMO-101',
      strategyName: 'NIFTY Bull Call Spread (Demo)',
      description: 'Buy 24200 CE + Sell 24500 CE (Dec Expiry) — demonstrates partial leg execution.',
      underlyingSymbol: 'NIFTY',
      expiryDate: '2026-12-31',
      status: StrategyExecutionStatus.partiallyExecuted,
      netPremiumAmount: 9187.50,
      isNetDebit: true,
      estimatedCharges: const OrderChargesEstimate(
        brokerage: 40.0,
        exchangeCharges: 14.05,
        stt: 5.91,
        stampDuty: 0.56,
        sebiCharges: 0.03,
        gst: 9.73,
      ),
      initiatedAt: baseTime.subtract(const Duration(hours: 3)),
      recommendationId: 102,
      legs: <StrategyOrderLegRecord>[
        const StrategyOrderLegRecord(
          legNumber: 1,
          tradingSymbol: 'NIFTY26DEC24200CE',
          instrumentName: 'NIFTY Dec 24200 Call',
          exchangeCode: 'NFO',
          side: TradeSide.buy,
          orderType: OrderType.limit,
          productType: ProductType.nrml,
          requestedQuantity: 75,
          filledQuantity: 75,
          averageFillPrice: 248.50,
          status: StrategyLegStatus.filled,
          linkedOrderId: 'ORD-DEMO-107',
          optionType: OptionType.ce,
          strikePrice: 24200,
          expiryDate: '2026-12-31',
          limitPrice: 248.50,
        ),
        const StrategyOrderLegRecord(
          legNumber: 2,
          tradingSymbol: 'NIFTY26DEC24500CE',
          instrumentName: 'NIFTY Dec 24500 Call',
          exchangeCode: 'NFO',
          side: TradeSide.sell,
          orderType: OrderType.limit,
          productType: ProductType.nrml,
          requestedQuantity: 75,
          filledQuantity: 0,
          averageFillPrice: 0,
          status: StrategyLegStatus.open,
          linkedOrderId: 'ORD-DEMO-108',
          optionType: OptionType.ce,
          strikePrice: 24500,
          expiryDate: '2026-12-31',
          limitPrice: 126.00,
        ),
      ],
    );

    _orders.addAll(<SimulatedOrderRecord>[
      pendingEquity,
      partialEquity,
      openEquity,
      leg2Order,
      leg1Order,
      rejectedEquity,
      executedEquity,
      cancelledEquity,
    ]);
    _strategyExecutions.add(seededStrategy);

    _trades.addAll(<SimulatedTradeRecord>[
      SimulatedTradeRecord(
        tradeId: 'TRD-DEMO-101',
        orderId: leg1Order.id,
        orderReference: leg1Order.orderReference,
        tradingSymbol: leg1Order.tradingSymbol,
        isDemo: true,
        instrumentName: leg1Order.instrumentName,
        exchangeCode: leg1Order.exchangeCode,
        side: leg1Order.side,
        productType: leg1Order.productType,
        filledQuantity: 75,
        fillPrice: 248.50,
        charges: leg1Order.estimatedCharges.totalCharges,
        executedAt: leg1Order.updatedAt,
        strategyExecutionId: strategyId,
      ),
      SimulatedTradeRecord(
        tradeId: 'TRD-DEMO-102',
        orderId: partialEquity.id,
        orderReference: partialEquity.orderReference,
        tradingSymbol: partialEquity.tradingSymbol,
        isDemo: true,
        instrumentName: partialEquity.instrumentName,
        exchangeCode: partialEquity.exchangeCode,
        side: partialEquity.side,
        productType: partialEquity.productType,
        filledQuantity: 10,
        fillPrice: 1858.00,
        charges: partialEquity.estimatedCharges.totalCharges * 0.5,
        executedAt: partialEquity.updatedAt,
      ),
      SimulatedTradeRecord(
        tradeId: 'TRD-DEMO-103',
        orderId: executedEquity.id,
        orderReference: executedEquity.orderReference,
        tradingSymbol: executedEquity.tradingSymbol,
        isDemo: true,
        instrumentName: executedEquity.instrumentName,
        exchangeCode: executedEquity.exchangeCode,
        side: executedEquity.side,
        productType: executedEquity.productType,
        filledQuantity: 6,
        fillPrice: 4112.00,
        charges: executedEquity.estimatedCharges.totalCharges,
        executedAt: executedEquity.updatedAt,
      ),
    ]);

    _activities.addAll(<AccountActivityRecord>[
      AccountActivityRecord(
        id: 'ACT-DEMO-201',
        isDemo: true,
        category: AccountActivityCategory.sip,
        title: 'Nippon India ETF Nifty 50 BeES',
        symbol: 'NIFTYBEES',
        amount: 15000.00,
        isCredit: false,
        quantityLabel: 'Monthly SIP • 55.88 units',
        statusLabel: 'Settled (Demo)',
        timestamp: DateTime(2026, 11, 28, 10, 0),
        referenceId: 'SIP-2026-11',
      ),
      AccountActivityRecord(
        id: 'ACT-DEMO-202',
        isDemo: true,
        category: AccountActivityCategory.trade,
        title: 'BUY 6 TCS @ ₹4,112.00 (Demo Fill)',
        symbol: 'TCS',
        amount: 24672.00,
        isCredit: false,
        quantityLabel: '6 shares',
        statusLabel: 'Settled (Demo)',
        timestamp: executedEquity.updatedAt,
        referenceId: 'TRD-DEMO-103',
      ),
      AccountActivityRecord(
        id: 'ACT-DEMO-203',
        isDemo: true,
        category: AccountActivityCategory.dividend,
        title: 'ITC Ltd.',
        symbol: 'ITC',
        amount: 1850.00,
        isCredit: true,
        quantityLabel: 'Interim Dividend Credit',
        statusLabel: 'Credited (Demo)',
        timestamp: DateTime(2026, 11, 19, 9, 15),
        referenceId: 'DIV-ITC-2026',
      ),
      AccountActivityRecord(
        id: 'ACT-DEMO-204',
        isDemo: true,
        category: AccountActivityCategory.charges,
        title: 'Estimated Statutory & Exchange Charges (Demo Batch)',
        symbol: 'STT / GST / EXCH',
        amount: tcsCharges.totalCharges,
        isCredit: false,
        quantityLabel: 'Fee ledger',
        statusLabel: 'Debited (Demo)',
        timestamp: executedEquity.updatedAt,
        referenceId: 'CHG-DEMO-103',
      ),
      AccountActivityRecord(
        id: 'ACT-DEMO-205',
        isDemo: true,
        category: AccountActivityCategory.sip,
        title: 'Parag Parikh Flexi Cap Fund',
        symbol: 'PPFCF',
        amount: 20000.00,
        isCredit: false,
        quantityLabel: 'SIP Installment • 242.10 units',
        statusLabel: 'Settled (Demo)',
        timestamp: DateTime(2026, 11, 15, 10, 0),
        referenceId: 'SIP-2026-10',
      ),
    ]);
  }

  @override
  SimulatedOrderRecord submitEquityOrder(
    EquityOrderDraft draft, {
    OrderSimulationOutcome simulation = OrderSimulationOutcome.executed,
  }) {
    final now = _clock();
    final orderId = _nextId('ORD-DEMO');
    final orderRef = 'DEMO-ORD-${now.year}-$_sequence';
    final charges = ChargesCalculator.estimateEquity(
      orderValue: draft.estimatedOrderValue,
      side: draft.side,
      productType: draft.productType,
    );

    final (status, filledQty, avgPrice, rejection) = switch (simulation) {
      OrderSimulationOutcome.executed => (
        OrderStatus.executed,
        draft.quantity,
        draft.effectiveReferencePrice,
        '',
      ),
      OrderSimulationOutcome.open => (OrderStatus.open, 0, 0.0, ''),
      OrderSimulationOutcome.pending => (OrderStatus.pending, 0, 0.0, ''),
      OrderSimulationOutcome.partiallyFilled => (
        OrderStatus.partiallyFilled,
        (draft.quantity / 2).ceil().clamp(1, draft.quantity),
        draft.effectiveReferencePrice,
        '',
      ),
      OrderSimulationOutcome.rejected => (
        OrderStatus.rejected,
        0,
        0.0,
        'Simulated RMS rejection for demonstration verification.',
      ),
    };

    final record = SimulatedOrderRecord(
      id: orderId,
      orderReference: orderRef,
      tradingSymbol: draft.instrument.tradingSymbol,
      isDemo: true,
      instrumentName: draft.instrument.name,
      exchangeCode: draft.exchangeCode,
      side: draft.side,
      orderType: draft.orderType,
      productType: draft.productType,
      quantity: draft.quantity,
      executedQuantity: filledQty,
      orderPrice: draft.limitPrice,
      triggerPrice: draft.triggerPrice,
      averageExecutionPrice: avgPrice,
      status: status,
      rejectionReason: rejection,
      submittedAt: now,
      updatedAt: now,
      estimatedCharges: charges,
      brokerAccountId: draft.brokerAccountId,
      brokerName: draft.brokerName,
      brokerAccountLabel: draft.brokerAccountLabel,
    );

    _orders.insert(0, record);

    if (filledQty > 0) {
      _recordTradeAndActivity(
        order: record,
        filledQuantity: filledQty,
        fillPrice: avgPrice,
        chargesAmount: charges.totalCharges * (filledQty / draft.quantity),
        timestamp: now,
      );
    }

    notifyListeners();
    return record;
  }

  @override
  SimulatedStrategyExecution submitStrategyOrder(
    MultiLegStrategyDraft draft, {
    OrderSimulationOutcome simulation = OrderSimulationOutcome.executed,
  }) {
    final now = _clock();
    final stratId = _nextId('STRAT-DEMO');
    final execCode = 'EXE-DEMO-$_sequence';
    final totalCharges = ChargesCalculator.estimateStrategy(draft.legs);

    var netCashflow = 0.0;
    final legRecords = <StrategyOrderLegRecord>[];

    for (var i = 0; i < draft.legs.length; i++) {
      final leg = draft.legs[i];
      netCashflow += leg.signedCashflow;

      // Support partial leg demo cleanly when simulation is partiallyFilled
      final OrderSimulationOutcome legSim;
      if (simulation == OrderSimulationOutcome.partiallyFilled) {
        legSim = i == 0
            ? OrderSimulationOutcome.executed
            : OrderSimulationOutcome.open;
      } else {
        legSim = simulation;
      }

      final (
        orderStatus,
        legStatus,
        filledQty,
        avgPrice,
        rejection,
      ) = switch (legSim) {
        OrderSimulationOutcome.executed => (
          OrderStatus.executed,
          StrategyLegStatus.filled,
          leg.totalQuantity,
          leg.effectivePrice,
          '',
        ),
        OrderSimulationOutcome.open => (
          OrderStatus.open,
          StrategyLegStatus.open,
          0,
          0.0,
          '',
        ),
        OrderSimulationOutcome.pending => (
          OrderStatus.pending,
          StrategyLegStatus.pending,
          0,
          0.0,
          '',
        ),
        OrderSimulationOutcome.partiallyFilled => (
          OrderStatus.partiallyFilled,
          StrategyLegStatus.partiallyFilled,
          (leg.totalQuantity / 2).ceil().clamp(1, leg.totalQuantity),
          leg.effectivePrice,
          '',
        ),
        OrderSimulationOutcome.rejected => (
          OrderStatus.rejected,
          StrategyLegStatus.rejected,
          0,
          0.0,
          'Simulated leg rejection.',
        ),
      };

      final orderId = _nextId('ORD-DEMO');
      final orderRef = 'DEMO-LEG-$_sequence';
      final legCharges = ChargesCalculator.estimateStrategy(<StrategyLegDraft>[
        leg,
      ]);

      final legOrder = SimulatedOrderRecord(
        id: orderId,
        orderReference: orderRef,
        tradingSymbol: leg.tradingSymbol,
        isDemo: true,
        instrumentName: leg.instrumentName,
        exchangeCode: leg.exchangeCode,
        side: leg.side,
        orderType: leg.orderType,
        productType: leg.productType,
        quantity: leg.totalQuantity,
        executedQuantity: filledQty,
        orderPrice: leg.limitPrice,
        triggerPrice: leg.triggerPrice,
        averageExecutionPrice: avgPrice,
        status: orderStatus,
        rejectionReason: rejection,
        submittedAt: now,
        updatedAt: now,
        estimatedCharges: legCharges,
        strategyExecutionId: stratId,
        legNumber: leg.legNumber,
        brokerAccountId: draft.brokerAccountId,
        brokerName: draft.brokerName,
        brokerAccountLabel: draft.brokerAccountLabel,
      );
      _orders.insert(0, legOrder);

      if (filledQty > 0) {
        _recordTradeAndActivity(
          order: legOrder,
          filledQuantity: filledQty,
          fillPrice: avgPrice,
          chargesAmount: legCharges.totalCharges,
          timestamp: now,
        );
      }

      legRecords.add(
        StrategyOrderLegRecord(
          legNumber: leg.legNumber,
          tradingSymbol: leg.tradingSymbol,
          instrumentName: leg.instrumentName,
          exchangeCode: leg.exchangeCode,
          side: leg.side,
          orderType: leg.orderType,
          productType: leg.productType,
          requestedQuantity: leg.totalQuantity,
          filledQuantity: filledQty,
          averageFillPrice: avgPrice,
          status: legStatus,
          linkedOrderId: orderId,
          optionType: leg.optionType,
          strikePrice: leg.strikePrice,
          expiryDate: leg.expiryDate,
          limitPrice: leg.limitPrice,
        ),
      );
    }

    final stratStatus = _computeStrategyStatus(legRecords);
    final execution = SimulatedStrategyExecution(
      id: stratId,
      executionCode: execCode,
      strategyName: draft.strategyName.trim(),
      description: draft.description.trim(),
      underlyingSymbol: draft.underlyingSymbol,
      expiryDate: draft.expiryDate,
      status: stratStatus,
      legs: List<StrategyOrderLegRecord>.unmodifiable(legRecords),
      netPremiumAmount: double.parse(netCashflow.abs().toStringAsFixed(2)),
      isNetDebit: netCashflow >= 0,
      estimatedCharges: totalCharges,
      initiatedAt: now,
      completedAt: stratStatus == StrategyExecutionStatus.completed
          ? now
          : null,
      recommendationId: draft.recommendationId,
      brokerAccountId: draft.brokerAccountId,
      brokerName: draft.brokerName,
      brokerAccountLabel: draft.brokerAccountLabel,
      isDemo: true,
    );

    _strategyExecutions.insert(0, execution);
    notifyListeners();
    return execution;
  }

  @override
  bool cancelOrder(String orderId) {
    final index = _orders.indexWhere((o) => o.id == orderId);
    if (index < 0) return false;

    final existing = _orders[index];
    if (!existing.canCancel) return false;

    final now = _clock();
    final updated = existing.copyWith(
      status: OrderStatus.cancelled,
      updatedAt: now,
    );
    _orders[index] = updated;

    if (updated.strategyExecutionId != null) {
      _reconcileStrategyExecution(updated.strategyExecutionId!, updated);
    }

    notifyListeners();
    return true;
  }

  void _recordTradeAndActivity({
    required SimulatedOrderRecord order,
    required int filledQuantity,
    required double fillPrice,
    required double chargesAmount,
    required DateTime timestamp,
  }) {
    final tradeId = _nextId('TRD-DEMO');
    final trade = SimulatedTradeRecord(
      tradeId: tradeId,
      orderId: order.id,
      orderReference: order.orderReference,
      tradingSymbol: order.tradingSymbol,
      instrumentName: order.instrumentName,
      exchangeCode: order.exchangeCode,
      side: order.side,
      productType: order.productType,
      filledQuantity: filledQuantity,
      fillPrice: fillPrice,
      charges: double.parse(chargesAmount.toStringAsFixed(2)),
      executedAt: timestamp,
      strategyExecutionId: order.strategyExecutionId,
      isDemo: true,
    );
    _trades.insert(0, trade);

    _activities.insert(
      0,
      AccountActivityRecord(
        id: _nextId('ACT-DEMO'),
        isDemo: true,
        category: AccountActivityCategory.trade,
        title:
            '${order.side.code} $filledQuantity ${order.tradingSymbol} @ ₹${fillPrice.toStringAsFixed(2)} (Demo)',
        symbol: order.tradingSymbol,
        amount: double.parse((filledQuantity * fillPrice).toStringAsFixed(2)),
        isCredit: order.side == TradeSide.sell,
        quantityLabel: '$filledQuantity qty',
        statusLabel: 'Simulated Fill',
        timestamp: timestamp,
        referenceId: tradeId,
      ),
    );

    if (chargesAmount > 0) {
      _activities.insert(
        1,
        AccountActivityRecord(
          id: _nextId('ACT-DEMO'),
          isDemo: true,
          category: AccountActivityCategory.charges,
          title: 'Est. Statutory Charges — ${order.tradingSymbol} (Demo)',
          symbol: order.tradingSymbol,
          amount: double.parse(chargesAmount.toStringAsFixed(2)),
          isCredit: false,
          quantityLabel: 'Est. fees',
          statusLabel: 'Simulated Estimate',
          timestamp: timestamp,
          referenceId: tradeId,
        ),
      );
    }
  }

  void _reconcileStrategyExecution(
    String strategyExecutionId,
    SimulatedOrderRecord cancelledOrder,
  ) {
    final stratIndex = _strategyExecutions.indexWhere(
      (s) => s.id == strategyExecutionId,
    );
    if (stratIndex < 0) return;

    final strat = _strategyExecutions[stratIndex];
    final updatedLegs = strat.legs
        .map((leg) {
          if (leg.linkedOrderId == cancelledOrder.id) {
            return leg.copyWith(status: StrategyLegStatus.cancelled);
          }
          return leg;
        })
        .toList(growable: false);

    final newStatus = _computeStrategyStatus(updatedLegs);
    _strategyExecutions[stratIndex] = strat.copyWith(
      status: newStatus,
      legs: updatedLegs,
      completedAt: newStatus == StrategyExecutionStatus.completed
          ? _clock()
          : strat.completedAt,
    );
  }

  StrategyExecutionStatus _computeStrategyStatus(
    List<StrategyOrderLegRecord> legs,
  ) {
    if (legs.isEmpty) return StrategyExecutionStatus.pending;
    final statuses = legs.map((l) => l.status).toSet();
    if (statuses.length == 1) {
      return switch (statuses.first) {
        StrategyLegStatus.filled => StrategyExecutionStatus.completed,
        StrategyLegStatus.rejected => StrategyExecutionStatus.failed,
        StrategyLegStatus.cancelled => StrategyExecutionStatus.cancelled,
        StrategyLegStatus.open => StrategyExecutionStatus.submitted,
        StrategyLegStatus.pending => StrategyExecutionStatus.pending,
        StrategyLegStatus.partiallyFilled =>
          StrategyExecutionStatus.partiallyExecuted,
      };
    }
    if (statuses.contains(StrategyLegStatus.filled) ||
        statuses.contains(StrategyLegStatus.partiallyFilled)) {
      return StrategyExecutionStatus.partiallyExecuted;
    }
    if (statuses.contains(StrategyLegStatus.open)) {
      return StrategyExecutionStatus.submitted;
    }
    return StrategyExecutionStatus.pending;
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
    final rec = const MockRecommendationRepository().getById(recommendationId);
    final now = _clock();

    if (rec != null && rec.legs.isNotEmpty) {
      final draftLegs = rec.legs
          .map((leg) {
            final side = leg.transactionType.toUpperCase() == 'SELL'
                ? TradeSide.sell
                : TradeSide.buy;
            final product = switch (leg.productType.toUpperCase()) {
              'MIS' => ProductType.mis,
              'NRML' => ProductType.nrml,
              _ => ProductType.cnc,
            };
            final isOption = leg.optionType != null;
            final optionType = switch (leg.optionType?.toUpperCase()) {
              'CE' => OptionType.ce,
              'PE' => OptionType.pe,
              _ => null,
            };
            final refPrice =
                leg.entryPriceMax ??
                leg.entryPriceMin ??
                leg.targetPrice ??
                100.0;
            return StrategyLegDraft(
              legNumber: leg.legNumber,
              underlyingSymbol: rec.underlyingSymbol,
              tradingSymbol: leg.tradingSymbol,
              instrumentName: leg.instrumentName,
              exchangeCode: leg.exchangeCode,
              side: side,
              isOption: isOption,
              optionType: optionType,
              strikePrice: leg.strikePrice,
              expiryDate: leg.expiryDate ?? rec.expiryDate,
              lotSize: leg.lotSize,
              lots: (leg.recommendedQuantity * lots).clamp(1, 100000),
              orderType: OrderType.limit,
              productType: product,
              simulatedLtp: refPrice,
              limitPrice: refPrice,
            );
          })
          .toList(growable: false);

      final created = submitStrategyOrder(
        MultiLegStrategyDraft(
          strategyName: strategyName ?? rec.title,
          description: rec.description,
          underlyingSymbol: underlyingSymbol ?? rec.underlyingSymbol,
          expiryDate: expiryDate ?? rec.expiryDate ?? '',
          legs: draftLegs,
          recommendationId: recommendationId,
          brokerAccountId: brokerAccountId,
          brokerName: brokerName,
          brokerAccountLabel: brokerAccountLabel,
        ),
      );
      final enriched = SimulatedStrategyExecution(
        id: created.id,
        executionCode: created.executionCode,
        strategyName: created.strategyName,
        description: created.description,
        underlyingSymbol: created.underlyingSymbol,
        expiryDate: created.expiryDate,
        status: created.status,
        legs: created.legs,
        netPremiumAmount: created.netPremiumAmount,
        isNetDebit: created.isNetDebit,
        estimatedCharges: created.estimatedCharges,
        initiatedAt: created.initiatedAt,
        completedAt: created.completedAt,
        recommendationId: recommendationId,
        recommendationCode: recommendationCode ?? rec.recommendationCode,
        recommendationVersion: recommendationVersion ?? rec.version,
        totalLots: lots,
        brokerAccountId: brokerAccountId,
        brokerName: brokerName,
        brokerAccountLabel: brokerAccountLabel,
        isDemo: true,
      );
      _strategyExecutions[0] = enriched;
      notifyListeners();
      return enriched;
    }

    final stratId = _nextId('STRAT-DEMO');
    final execCode = 'EXE-DEMO-$_sequence';
    final execution = SimulatedStrategyExecution(
      id: stratId,
      executionCode: execCode,
      strategyName:
          strategyName ?? rec?.title ?? 'Recommendation #$recommendationId',
      description:
          rec?.description ??
          'Demo execution for recommendation #$recommendationId.',
      underlyingSymbol: underlyingSymbol ?? rec?.underlyingSymbol ?? '',
      expiryDate: expiryDate ?? rec?.expiryDate ?? '',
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
      initiatedAt: now,
      completedAt: now,
      recommendationId: recommendationId,
      recommendationCode: recommendationCode ?? rec?.recommendationCode,
      recommendationVersion: recommendationVersion ?? rec?.version,
      totalLots: lots,
      brokerAccountId: brokerAccountId,
      brokerName: brokerName,
      brokerAccountLabel: brokerAccountLabel,
      isDemo: true,
    );
    _strategyExecutions.insert(0, execution);
    notifyListeners();
    return execution;
  }
}

/// Production-path repository starting with empty order, execution, and activity lists.
class EmptyOrderRepository extends OrderRepository {
  EmptyOrderRepository();

  final List<SimulatedOrderRecord> _orders = <SimulatedOrderRecord>[];
  final List<SimulatedStrategyExecution> _strategyExecutions =
      <SimulatedStrategyExecution>[];
  final List<SimulatedTradeRecord> _trades = <SimulatedTradeRecord>[];
  final List<AccountActivityRecord> _activities = <AccountActivityRecord>[];

  @override
  bool get supportsAdHocOrderPlacement => false;

  @override
  bool get supportsActivityLedger => false;

  @override
  List<SimulatedOrderRecord> get orders =>
      List<SimulatedOrderRecord>.unmodifiable(_orders);

  @override
  List<SimulatedStrategyExecution> get strategyExecutions =>
      List<SimulatedStrategyExecution>.unmodifiable(_strategyExecutions);

  @override
  List<SimulatedTradeRecord> get trades =>
      List<SimulatedTradeRecord>.unmodifiable(_trades);

  @override
  List<AccountActivityRecord> get activities =>
      List<AccountActivityRecord>.unmodifiable(_activities);

  @override
  SimulatedOrderRecord submitEquityOrder(
    EquityOrderDraft draft, {
    OrderSimulationOutcome simulation = OrderSimulationOutcome.executed,
  }) {
    throw StateError('Order placement requires a connected broker account.');
  }

  @override
  SimulatedStrategyExecution submitStrategyOrder(
    MultiLegStrategyDraft draft, {
    OrderSimulationOutcome simulation = OrderSimulationOutcome.executed,
  }) {
    throw StateError(
      'Strategy order placement requires a connected broker account.',
    );
  }

  @override
  bool cancelOrder(String orderId) {
    final idx = _orders.indexWhere((o) => o.id == orderId);
    if (idx >= 0) {
      _orders[idx] = _orders[idx].copyWith(status: OrderStatus.cancelled);
      notifyListeners();
      return true;
    }
    return false;
  }
}
