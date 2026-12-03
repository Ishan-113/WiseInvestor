import 'package:flutter/foundation.dart';

import '../../shared/broker_boundary.dart';

/// Product type classification for broker positions.
enum PositionProductType {
  intraday('MIS', 'Intraday (MIS)'),
  delivery('CNC', 'Delivery (CNC)'),
  carryForward('NRML', 'Carry Forward (NRML)');

  const PositionProductType(this.code, this.label);

  final String code;
  final String label;
}

/// Filter options for Open vs Closed positions.
enum PositionStatusFilter {
  all('All Positions'),
  open('Open'),
  closed('Closed');

  const PositionStatusFilter(this.label);

  final String label;
}

/// Sorting options for the Holdings table and cards.
enum HoldingSortField {
  currentValue('Current Value'),
  unrealizedPnl('Unrealized P&L'),
  pnlPercent('Return %'),
  symbol('Symbol (A-Z)');

  const HoldingSortField(this.label);

  final String label;
}

/// Individual equity / ETF holding belonging to a specific [ConnectedBrokerAccount].
@immutable
class BrokerHoldingItem {
  const BrokerHoldingItem({
    required this.id,
    required this.brokerAccountId,
    required this.brokerCode,
    required this.tradingSymbol,
    required this.instrumentName,
    required this.exchangeCode,
    required this.quantity,
    required this.averagePrice,
    required this.currentPrice,
    this.lastSyncedAt,
    this.isSimulated = false,
  });

  final String id;
  final String brokerAccountId;
  final String brokerCode;
  final String tradingSymbol;
  final String instrumentName;
  final String exchangeCode;
  final int quantity;
  final double averagePrice;
  final double currentPrice;
  final DateTime? lastSyncedAt;
  final bool isSimulated;

  double get investedValue => quantity * averagePrice;

  double get currentValue => quantity * currentPrice;

  double get unrealizedPnl => currentValue - investedValue;

  double get unrealizedPnlPercent =>
      investedValue == 0 ? 0.0 : (unrealizedPnl / investedValue) * 100;

  bool get isProfit => unrealizedPnl >= 0;
}

/// Aggregated holdings totals mathematically derived from [BrokerHoldingItem] rows.
@immutable
class HoldingsSummary {
  const HoldingsSummary({
    required this.totalInvestedValue,
    required this.totalCurrentValue,
    required this.totalUnrealizedPnl,
    required this.totalUnrealizedPnlPercent,
    required this.holdingsCount,
  });

  factory HoldingsSummary.fromHoldings(List<BrokerHoldingItem> holdings) {
    final invested = holdings.fold<double>(
      0.0,
      (sum, item) => sum + item.investedValue,
    );
    final current = holdings.fold<double>(
      0.0,
      (sum, item) => sum + item.currentValue,
    );
    final pnl = current - invested;
    final pct = invested == 0 ? 0.0 : (pnl / invested) * 100;
    return HoldingsSummary(
      totalInvestedValue: invested,
      totalCurrentValue: current,
      totalUnrealizedPnl: pnl,
      totalUnrealizedPnlPercent: pct,
      holdingsCount: holdings.length,
    );
  }

  final double totalInvestedValue;
  final double totalCurrentValue;
  final double totalUnrealizedPnl;
  final double totalUnrealizedPnlPercent;
  final int holdingsCount;

  bool get isProfit => totalUnrealizedPnl >= 0;
}

/// Individual trading position belonging to a specific [ConnectedBrokerAccount].
///
/// Explicitly separates [realizedPnl] (from closed quantity) and [unrealizedPnl]
/// (mark-to-market on open [netQuantity] only). Closed positions always have
/// `netQuantity == 0` and `unrealizedPnl == 0.0`.
@immutable
class BrokerPositionItem {
  const BrokerPositionItem({
    required this.id,
    required this.brokerAccountId,
    required this.brokerCode,
    required this.tradingSymbol,
    required this.instrumentName,
    required this.exchangeCode,
    required this.productType,
    required this.buyQuantity,
    required this.sellQuantity,
    required this.averageBuyPrice,
    required this.averageSellPrice,
    required this.lastTradedPrice,
    required this.realizedPnl,
    this.unrealizedPnlOverride,
    this.lastSyncedAt,
    this.isSimulated = false,
  });

  final String id;
  final String brokerAccountId;
  final String brokerCode;
  final String tradingSymbol;
  final String instrumentName;
  final String exchangeCode;
  final PositionProductType productType;
  final int buyQuantity;
  final int sellQuantity;
  final double averageBuyPrice;
  final double averageSellPrice;
  final double lastTradedPrice;
  final double realizedPnl;
  final double? unrealizedPnlOverride;
  final DateTime? lastSyncedAt;
  final bool isSimulated;

  int get netQuantity => buyQuantity - sellQuantity;

  bool get isOpen => netQuantity != 0;

  bool get isClosed => netQuantity == 0;

  double get averagePrice {
    if (netQuantity > 0) return averageBuyPrice;
    if (netQuantity < 0) return averageSellPrice;
    return averageBuyPrice > 0 ? averageBuyPrice : averageSellPrice;
  }

  /// Mark-to-market unrealized P&L strictly on the remaining open [netQuantity].
  double get unrealizedPnl {
    if (unrealizedPnlOverride != null) return unrealizedPnlOverride!;
    if (netQuantity > 0) {
      return (lastTradedPrice - averageBuyPrice) * netQuantity;
    }
    if (netQuantity < 0) {
      return (averageSellPrice - lastTradedPrice) * (-netQuantity);
    }
    return 0.0;
  }

  double get netPnl => realizedPnl + unrealizedPnl;

  bool get isNetPositive => netPnl >= 0;
}

/// Aggregated position P&L summary strictly separating realized vs unrealized P&L.
@immutable
class PositionsSummary {
  const PositionsSummary({
    required this.totalRealizedPnl,
    required this.totalUnrealizedPnl,
    required this.totalNetPnl,
    required this.openCount,
    required this.closedCount,
  });

  factory PositionsSummary.fromPositions(List<BrokerPositionItem> positions) {
    final realized = positions.fold<double>(
      0.0,
      (sum, item) => sum + item.realizedPnl,
    );
    final unrealized = positions.fold<double>(
      0.0,
      (sum, item) => sum + item.unrealizedPnl,
    );
    final openCount = positions.where((p) => p.isOpen).length;
    final closedCount = positions.length - openCount;
    return PositionsSummary(
      totalRealizedPnl: realized,
      totalUnrealizedPnl: unrealized,
      totalNetPnl: realized + unrealized,
      openCount: openCount,
      closedCount: closedCount,
    );
  }

  final double totalRealizedPnl;
  final double totalUnrealizedPnl;
  final double totalNetPnl;
  final int openCount;
  final int closedCount;

  bool get isNetPositive => totalNetPnl >= 0;
}

/// Funds & margin snapshot for a specific [ConnectedBrokerAccount].
///
/// [supportsWithdrawableCashDistinction] is explicitly `false` in demo mode so
/// the UI never represents simulated available balance as withdrawable cash.
@immutable
class BrokerFundsSummary {
  const BrokerFundsSummary({
    required this.brokerAccountId,
    required this.brokerCode,
    required this.brokerName,
    required this.accountLabel,
    required this.availableBalance,
    required this.usedMargin,
    required this.availableMargin,
    required this.collateral,
    required this.lastSyncedAt,
    this.currency = 'INR',
    this.supportsWithdrawableCashDistinction = false,
    this.hasData = true,
    this.isSimulated = false,
  });

  final String brokerAccountId;
  final String brokerCode;
  final String brokerName;
  final String accountLabel;
  final double availableBalance;
  final double usedMargin;
  final double availableMargin;
  final double collateral;
  final DateTime lastSyncedAt;
  final String currency;
  final bool supportsWithdrawableCashDistinction;
  final bool hasData;
  final bool isSimulated;

  double get totalMarginPool => availableBalance + collateral;

  double get utilizationRatio {
    final pool = usedMargin + availableMargin;
    if (pool <= 0) return 0.0;
    return (usedMargin / pool).clamp(0.0, 1.0);
  }
}

/// Complete broker-account-scoped snapshot of Holdings, Positions, and Funds.
@immutable
class BrokerAccountPortfolioSnapshot {
  BrokerAccountPortfolioSnapshot({
    required this.account,
    required this.holdings,
    required this.positions,
    required this.funds,
    required this.lastSyncedAt,
    this.isSimulated = false,
    this.errorMessage,
  }) : holdingsSummary = HoldingsSummary.fromHoldings(holdings),
       positionsSummary = PositionsSummary.fromPositions(positions);

  final ConnectedBrokerAccount account;
  final List<BrokerHoldingItem> holdings;
  final List<BrokerPositionItem> positions;
  final BrokerFundsSummary funds;
  final DateTime lastSyncedAt;
  final bool isSimulated;
  final String? errorMessage;

  final HoldingsSummary holdingsSummary;
  final PositionsSummary positionsSummary;
}
