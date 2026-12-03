import 'package:flutter/foundation.dart';

import '../../markets/models/market_models.dart';

/// Order transaction direction.
enum TradeSide {
  buy('BUY', 'Buy'),
  sell('SELL', 'Sell');

  const TradeSide(this.code, this.label);

  final String code;
  final String label;
}

/// Supported order types aligned with Backend `OrderRequest.order_type`.
enum OrderType {
  market('MARKET', 'Market'),
  limit('LIMIT', 'Limit'),
  sl('SL', 'Stop-Loss (SL)'),
  slm('SL-M', 'Stop-Loss Market (SL-M)');

  const OrderType(this.code, this.label);

  final String code;
  final String label;

  bool get requiresLimitPrice =>
      this == OrderType.limit || this == OrderType.sl;

  bool get requiresTriggerPrice =>
      this == OrderType.sl || this == OrderType.slm;
}

/// Supported product types aligned with Backend `OrderRequest.product_type`.
enum ProductType {
  cnc('CNC', 'Delivery (CNC)', 'Long-term equity delivery'),
  mis('MIS', 'Intraday (MIS)', 'Intraday square-off'),
  nrml('NRML', 'Carry Forward (NRML)', 'F&O positional carry forward');

  const ProductType(this.code, this.label, this.description);

  final String code;
  final String label;
  final String description;
}

/// Demonstration order lifecycle statuses aligned with Backend `BrokerOrder.OrderStatus`.
enum OrderStatus {
  open('OPEN', 'Open'),
  pending('PENDING', 'Pending'),
  partiallyFilled('PARTIAL', 'Partially filled'),
  executed('COMPLETE', 'Executed'),
  rejected('REJECTED', 'Rejected'),
  cancelled('CANCELLED', 'Cancelled');

  const OrderStatus(this.backendCode, this.label);

  final String backendCode;
  final String label;

  bool get isCancellable =>
      this == OrderStatus.open ||
      this == OrderStatus.pending ||
      this == OrderStatus.partiallyFilled;
}

/// Strategy-level execution batch status aligned with Backend `TradeExecution.ExecutionStatus`.
enum StrategyExecutionStatus {
  pending('PENDING', 'Pending'),
  submitted('SUBMITTED', 'Submitted'),
  partiallyExecuted('PARTIAL', 'Partially executed'),
  completed('COMPLETED', 'Completed'),
  failed('FAILED', 'Failed'),
  cancelled('CANCELLED', 'Cancelled');

  const StrategyExecutionStatus(this.backendCode, this.label);

  final String backendCode;
  final String label;
}

/// Individual leg status within a multi-leg strategy execution.
enum StrategyLegStatus {
  pending('PENDING', 'Pending'),
  open('OPEN', 'Open'),
  partiallyFilled('PARTIAL', 'Partially filled'),
  filled('FILLED', 'Filled'),
  rejected('FAILED', 'Rejected'),
  cancelled('CANCELLED', 'Cancelled');

  const StrategyLegStatus(this.backendCode, this.label);

  final String backendCode;
  final String label;

  bool get isCancellable =>
      this == StrategyLegStatus.pending ||
      this == StrategyLegStatus.open ||
      this == StrategyLegStatus.partiallyFilled;
}

/// Option contract type.
enum OptionType {
  ce('CE', 'Call (CE)'),
  pe('PE', 'Put (PE)');

  const OptionType(this.code, this.label);

  final String code;
  final String label;
}

/// Simulation behavior selector for deterministic frontend demonstrations.
enum OrderSimulationOutcome {
  executed('Simulated Executed', 'Simulates immediate full fill'),
  open('Simulated Open', 'Simulates open order resting on book'),
  pending('Simulated Pending', 'Simulates pending acknowledgement'),
  partiallyFilled('Simulated Partial Fill', 'Simulates 50% immediate fill'),
  rejected('Simulated Rejected', 'Simulates RMS/margin rejection');

  const OrderSimulationOutcome(this.label, this.description);

  final String label;
  final String description;
}

/// Estimated Indian statutory charges & brokerage breakdown (strictly an estimate).
@immutable
class OrderChargesEstimate {
  const OrderChargesEstimate({
    required this.brokerage,
    required this.exchangeCharges,
    required this.stt,
    required this.stampDuty,
    required this.sebiCharges,
    required this.gst,
    this.isEstimate = true,
  });

  final double brokerage;
  final double exchangeCharges;
  final double stt;
  final double stampDuty;
  final double sebiCharges;
  final double gst;
  final bool isEstimate;

  double get totalCharges =>
      brokerage + exchangeCharges + stt + stampDuty + sebiCharges + gst;
}

/// Draft equity order prior to validation & simulated submission.
@immutable
class EquityOrderDraft {
  const EquityOrderDraft({
    required this.instrument,
    required this.side,
    required this.exchangeCode,
    required this.orderType,
    required this.productType,
    required this.quantity,
    this.limitPrice,
    this.triggerPrice,
    this.brokerAccountId,
    this.brokerName,
    this.brokerAccountLabel,
  });

  final MarketInstrument instrument;
  final TradeSide side;
  final String exchangeCode;
  final OrderType orderType;
  final ProductType productType;
  final int quantity;
  final double? limitPrice;
  final double? triggerPrice;
  final String? brokerAccountId;
  final String? brokerName;
  final String? brokerAccountLabel;

  double get effectiveReferencePrice {
    if (orderType.requiresLimitPrice && limitPrice != null && limitPrice! > 0) {
      return limitPrice!;
    }
    if (orderType == OrderType.slm &&
        triggerPrice != null &&
        triggerPrice! > 0) {
      return triggerPrice!;
    }
    return instrument.lastPrice;
  }

  double get estimatedOrderValue => quantity * effectiveReferencePrice;
}

/// Simulated order instruction record stored in the shared order repository.
@immutable
class SimulatedOrderRecord {
  const SimulatedOrderRecord({
    required this.id,
    required this.orderReference,
    required this.tradingSymbol,
    required this.instrumentName,
    required this.exchangeCode,
    required this.side,
    required this.orderType,
    required this.productType,
    required this.quantity,
    required this.executedQuantity,
    required this.status,
    required this.submittedAt,
    required this.updatedAt,
    required this.estimatedCharges,
    this.orderPrice,
    this.triggerPrice,
    this.averageExecutionPrice = 0,
    this.rejectionReason = '',
    this.strategyExecutionId,
    this.legNumber,
    this.brokerAccountId,
    this.brokerName,
    this.brokerAccountLabel,
    this.isDemo = false,
  });

  final String id;
  final String orderReference;
  final String tradingSymbol;
  final String instrumentName;
  final String exchangeCode;
  final TradeSide side;
  final OrderType orderType;
  final ProductType productType;
  final int quantity;
  final int executedQuantity;
  final OrderStatus status;
  final DateTime submittedAt;
  final DateTime updatedAt;
  final OrderChargesEstimate estimatedCharges;
  final double? orderPrice;
  final double? triggerPrice;
  final double averageExecutionPrice;
  final String rejectionReason;
  final String? strategyExecutionId;
  final int? legNumber;
  final String? brokerAccountId;
  final String? brokerName;
  final String? brokerAccountLabel;
  final bool isDemo;

  int get pendingQuantity => (quantity - executedQuantity).clamp(0, quantity);

  bool get canCancel => status.isCancellable;

  bool get isStrategyLeg => strategyExecutionId != null;

  double get referenceOrderValue {
    final price = averageExecutionPrice > 0
        ? averageExecutionPrice
        : (orderPrice ?? triggerPrice ?? 0);
    return quantity * price;
  }

  SimulatedOrderRecord copyWith({
    int? executedQuantity,
    OrderStatus? status,
    DateTime? updatedAt,
    double? averageExecutionPrice,
    String? rejectionReason,
  }) {
    return SimulatedOrderRecord(
      id: id,
      orderReference: orderReference,
      tradingSymbol: tradingSymbol,
      instrumentName: instrumentName,
      exchangeCode: exchangeCode,
      side: side,
      orderType: orderType,
      productType: productType,
      quantity: quantity,
      executedQuantity: executedQuantity ?? this.executedQuantity,
      status: status ?? this.status,
      submittedAt: submittedAt,
      updatedAt: updatedAt ?? this.updatedAt,
      estimatedCharges: estimatedCharges,
      orderPrice: orderPrice,
      triggerPrice: triggerPrice,
      averageExecutionPrice:
          averageExecutionPrice ?? this.averageExecutionPrice,
      rejectionReason: rejectionReason ?? this.rejectionReason,
      strategyExecutionId: strategyExecutionId,
      legNumber: legNumber,
      brokerAccountId: brokerAccountId,
      brokerName: brokerName,
      brokerAccountLabel: brokerAccountLabel,
      isDemo: isDemo,
    );
  }
}

/// Completed or partial trade fill (distinct from order instructions).
@immutable
class SimulatedTradeRecord {
  const SimulatedTradeRecord({
    required this.tradeId,
    required this.orderId,
    required this.orderReference,
    required this.tradingSymbol,
    required this.instrumentName,
    required this.exchangeCode,
    required this.side,
    required this.productType,
    required this.filledQuantity,
    required this.fillPrice,
    required this.charges,
    required this.executedAt,
    this.strategyExecutionId,
    this.isDemo = false,
  });

  final String tradeId;
  final String orderId;
  final String orderReference;
  final String tradingSymbol;
  final String instrumentName;
  final String exchangeCode;
  final TradeSide side;
  final ProductType productType;
  final int filledQuantity;
  final double fillPrice;
  final double charges;
  final DateTime executedAt;
  final String? strategyExecutionId;
  final bool isDemo;

  double get tradeValue => filledQuantity * fillPrice;
}

/// Broader financial account activity categories (distinct from Orders & Trades).
enum AccountActivityCategory {
  trade('Trade'),
  sip('SIP'),
  dividend('Dividend'),
  charges('Charges');

  const AccountActivityCategory(this.label);

  final String label;
}

/// Financial transaction ledger entry in Activity.
@immutable
class AccountActivityRecord {
  const AccountActivityRecord({
    required this.id,
    required this.category,
    required this.title,
    required this.symbol,
    required this.amount,
    required this.isCredit,
    required this.quantityLabel,
    required this.statusLabel,
    required this.timestamp,
    this.referenceId,
    this.isDemo = false,
  });

  final String id;
  final AccountActivityCategory category;
  final String title;
  final String symbol;
  final double amount;
  final bool isCredit;
  final String quantityLabel;
  final String statusLabel;
  final DateTime timestamp;
  final String? referenceId;
  final bool isDemo;
}

/// Mutable-friendly immutable draft for a single leg in the Multi-leg Strategy Builder.
@immutable
class StrategyLegDraft {
  const StrategyLegDraft({
    required this.legNumber,
    required this.underlyingSymbol,
    required this.tradingSymbol,
    required this.instrumentName,
    required this.exchangeCode,
    required this.side,
    required this.isOption,
    required this.lotSize,
    required this.lots,
    required this.orderType,
    required this.productType,
    required this.simulatedLtp,
    this.optionType,
    this.strikePrice,
    this.expiryDate,
    this.limitPrice,
    this.triggerPrice,
  });

  final int legNumber;
  final String underlyingSymbol;
  final String tradingSymbol;
  final String instrumentName;
  final String exchangeCode;
  final TradeSide side;
  final bool isOption;
  final OptionType? optionType;
  final double? strikePrice;
  final String? expiryDate;
  final int lotSize;
  final int lots;
  final OrderType orderType;
  final ProductType productType;
  final double simulatedLtp;
  final double? limitPrice;
  final double? triggerPrice;

  int get totalQuantity => lots * lotSize;

  double get effectivePrice {
    if (orderType.requiresLimitPrice && limitPrice != null && limitPrice! > 0) {
      return limitPrice!;
    }
    if (orderType == OrderType.slm &&
        triggerPrice != null &&
        triggerPrice! > 0) {
      return triggerPrice!;
    }
    return simulatedLtp;
  }

  double get signedCashflow =>
      (side == TradeSide.buy ? 1 : -1) * effectivePrice * totalQuantity;

  StrategyLegDraft copyWith({
    int? legNumber,
    String? underlyingSymbol,
    String? tradingSymbol,
    String? instrumentName,
    String? exchangeCode,
    TradeSide? side,
    bool? isOption,
    OptionType? optionType,
    double? strikePrice,
    String? expiryDate,
    int? lotSize,
    int? lots,
    OrderType? orderType,
    ProductType? productType,
    double? simulatedLtp,
    double? limitPrice,
    bool clearLimitPrice = false,
    double? triggerPrice,
    bool clearTriggerPrice = false,
  }) {
    return StrategyLegDraft(
      legNumber: legNumber ?? this.legNumber,
      underlyingSymbol: underlyingSymbol ?? this.underlyingSymbol,
      tradingSymbol: tradingSymbol ?? this.tradingSymbol,
      instrumentName: instrumentName ?? this.instrumentName,
      exchangeCode: exchangeCode ?? this.exchangeCode,
      side: side ?? this.side,
      isOption: isOption ?? this.isOption,
      optionType: optionType ?? this.optionType,
      strikePrice: strikePrice ?? this.strikePrice,
      expiryDate: expiryDate ?? this.expiryDate,
      lotSize: lotSize ?? this.lotSize,
      lots: lots ?? this.lots,
      orderType: orderType ?? this.orderType,
      productType: productType ?? this.productType,
      simulatedLtp: simulatedLtp ?? this.simulatedLtp,
      limitPrice: clearLimitPrice ? null : (limitPrice ?? this.limitPrice),
      triggerPrice: clearTriggerPrice
          ? null
          : (triggerPrice ?? this.triggerPrice),
    );
  }
}

/// Complete multi-leg strategy draft before simulated submission.
@immutable
class MultiLegStrategyDraft {
  const MultiLegStrategyDraft({
    required this.strategyName,
    required this.description,
    required this.underlyingSymbol,
    required this.expiryDate,
    required this.legs,
    this.recommendationId,
    this.brokerAccountId,
    this.brokerName,
    this.brokerAccountLabel,
  });

  final String strategyName;
  final String description;
  final String underlyingSymbol;
  final String expiryDate;
  final List<StrategyLegDraft> legs;
  final int? recommendationId;
  final String? brokerAccountId;
  final String? brokerName;
  final String? brokerAccountLabel;
}

/// Validation result for multi-leg strategies.
@immutable
class StrategyValidationResult {
  const StrategyValidationResult({
    required this.errors,
    required this.warnings,
  });

  final List<String> errors;
  final List<String> warnings;

  bool get isValid => errors.isEmpty;
}

/// Payoff and risk summary for a multi-leg strategy.
@immutable
class StrategyPayoffAnalysis {
  const StrategyPayoffAnalysis({
    required this.netPremiumAmount,
    required this.isNetDebit,
    required this.grossTurnover,
    required this.estimatedCharges,
    required this.maxProfit,
    required this.maxLoss,
    required this.breakevens,
    required this.riskSummary,
    required this.calculationNote,
  });

  final double netPremiumAmount;
  final bool isNetDebit;
  final double grossTurnover;
  final OrderChargesEstimate estimatedCharges;

  /// Null when payoff is unbounded or not calculable across mixed structures.
  final double? maxProfit;

  /// Null when loss is unbounded or not calculable across mixed structures.
  final double? maxLoss;

  final List<double> breakevens;
  final String riskSummary;
  final String calculationNote;
}

/// Submitted individual leg inside a [SimulatedStrategyExecution].
@immutable
class StrategyOrderLegRecord {
  const StrategyOrderLegRecord({
    required this.legNumber,
    required this.tradingSymbol,
    required this.instrumentName,
    required this.exchangeCode,
    required this.side,
    required this.orderType,
    required this.productType,
    required this.requestedQuantity,
    required this.filledQuantity,
    required this.averageFillPrice,
    required this.status,
    required this.linkedOrderId,
    this.optionType,
    this.strikePrice,
    this.expiryDate,
    this.limitPrice,
    this.remarks,
  });

  final int legNumber;
  final String tradingSymbol;
  final String instrumentName;
  final String exchangeCode;
  final TradeSide side;
  final OrderType orderType;
  final ProductType productType;
  final int requestedQuantity;
  final int filledQuantity;
  final double averageFillPrice;
  final StrategyLegStatus status;
  final String linkedOrderId;
  final OptionType? optionType;
  final double? strikePrice;
  final String? expiryDate;
  final double? limitPrice;
  final String? remarks;

  StrategyOrderLegRecord copyWith({
    int? filledQuantity,
    double? averageFillPrice,
    StrategyLegStatus? status,
    String? remarks,
  }) {
    return StrategyOrderLegRecord(
      legNumber: legNumber,
      tradingSymbol: tradingSymbol,
      instrumentName: instrumentName,
      exchangeCode: exchangeCode,
      side: side,
      orderType: orderType,
      productType: productType,
      requestedQuantity: requestedQuantity,
      filledQuantity: filledQuantity ?? this.filledQuantity,
      averageFillPrice: averageFillPrice ?? this.averageFillPrice,
      status: status ?? this.status,
      linkedOrderId: linkedOrderId,
      optionType: optionType,
      strikePrice: strikePrice,
      expiryDate: expiryDate,
      limitPrice: limitPrice,
      remarks: remarks ?? this.remarks,
    );
  }
}

/// Strategy execution batch record, keeping overall strategy status separate
/// from individual leg statuses.
@immutable
class SimulatedStrategyExecution {
  const SimulatedStrategyExecution({
    required this.id,
    required this.executionCode,
    required this.strategyName,
    required this.description,
    required this.underlyingSymbol,
    required this.expiryDate,
    required this.status,
    required this.legs,
    required this.netPremiumAmount,
    required this.isNetDebit,
    required this.estimatedCharges,
    required this.initiatedAt,
    this.completedAt,
    this.recommendationId,
    this.recommendationCode,
    this.recommendationVersion,
    this.totalLots,
    this.brokerAccountId,
    this.brokerName,
    this.brokerAccountLabel,
    this.actualRealizedPnl,
    this.actualUnrealizedPnl,
    this.remarks,
    this.isDemo = false,
  });

  final String id;
  final String executionCode;
  final String strategyName;
  final String description;
  final String underlyingSymbol;
  final String expiryDate;
  final StrategyExecutionStatus status;
  final List<StrategyOrderLegRecord> legs;
  final double netPremiumAmount;
  final bool isNetDebit;
  final OrderChargesEstimate estimatedCharges;
  final DateTime initiatedAt;
  final DateTime? completedAt;
  final int? recommendationId;
  final String? recommendationCode;
  final int? recommendationVersion;
  final int? totalLots;
  final String? brokerAccountId;
  final String? brokerName;
  final String? brokerAccountLabel;
  final double? actualRealizedPnl;
  final double? actualUnrealizedPnl;
  final String? remarks;
  final bool isDemo;

  double? get actualNetPnl {
    if (actualRealizedPnl == null && actualUnrealizedPnl == null) return null;
    return (actualRealizedPnl ?? 0) + (actualUnrealizedPnl ?? 0);
  }

  SimulatedStrategyExecution copyWith({
    StrategyExecutionStatus? status,
    List<StrategyOrderLegRecord>? legs,
    DateTime? completedAt,
    double? actualRealizedPnl,
    double? actualUnrealizedPnl,
    String? remarks,
  }) {
    return SimulatedStrategyExecution(
      id: id,
      executionCode: executionCode,
      strategyName: strategyName,
      description: description,
      underlyingSymbol: underlyingSymbol,
      expiryDate: expiryDate,
      status: status ?? this.status,
      legs: legs ?? this.legs,
      netPremiumAmount: netPremiumAmount,
      isNetDebit: isNetDebit,
      estimatedCharges: estimatedCharges,
      initiatedAt: initiatedAt,
      completedAt: completedAt ?? this.completedAt,
      recommendationId: recommendationId,
      recommendationCode: recommendationCode,
      recommendationVersion: recommendationVersion,
      totalLots: totalLots,
      brokerAccountId: brokerAccountId,
      brokerName: brokerName,
      brokerAccountLabel: brokerAccountLabel,
      actualRealizedPnl: actualRealizedPnl ?? this.actualRealizedPnl,
      actualUnrealizedPnl: actualUnrealizedPnl ?? this.actualUnrealizedPnl,
      remarks: remarks ?? this.remarks,
      isDemo: isDemo,
    );
  }
}
