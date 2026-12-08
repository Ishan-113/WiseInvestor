import 'package:flutter/foundation.dart';

/// Supported historical chart periods on the User Dashboard.
enum PerformanceTimeframe {
  oneWeek('1W', 'Past 7 days'),
  oneMonth('1M', 'Past 1 month'),
  threeMonths('3M', 'Past 3 months'),
  sixMonths('6M', 'Past 6 months'),
  oneYear('1Y', 'Past 1 year'),
  all('ALL', 'Since inception');

  const PerformanceTimeframe(this.label, this.description);

  final String label;
  final String description;
}

/// Single portfolio valuation point within a [PerformanceSeries].
@immutable
class PerformancePoint {
  const PerformancePoint({required this.dateLabel, required this.value});

  final String dateLabel;
  final double value;
}

/// Portfolio performance trajectory for a selected [PerformanceTimeframe].
@immutable
class PerformanceSeries {
  const PerformanceSeries({required this.timeframe, required this.points});

  final PerformanceTimeframe timeframe;
  final List<PerformancePoint> points;

  double get startValue => points.isEmpty ? 0.0 : points.first.value;

  double get endValue => points.isEmpty ? 0.0 : points.last.value;

  double get changeAmount => points.length < 2 ? 0.0 : endValue - startValue;

  double get changePercent => (points.length < 2 || startValue == 0)
      ? 0.0
      : (changeAmount / startValue) * 100;

  bool get isPositive => changeAmount >= 0;
}

/// High-level portfolio summary metrics derived from invested capital and value.
@immutable
class PortfolioSummary {
  const PortfolioSummary({
    required this.totalInvested,
    required this.currentValue,
    required this.dayChangeAmount,
    required this.dayChangePercent,
    required this.totalHoldingsCount,
    this.hasData = true,
    this.hasDayChange = true,
    this.realizedPnl,
    this.unrealizedPnl,
    this.totalPnlOverride,
    this.availableFunds,
    this.connectedBrokerCount = 0,
  });

  final double totalInvested;
  final double currentValue;
  final double dayChangeAmount;
  final double dayChangePercent;
  final int totalHoldingsCount;
  final bool hasData;
  final bool hasDayChange;
  final double? realizedPnl;
  final double? unrealizedPnl;
  final double? totalPnlOverride;
  final double? availableFunds;
  final int connectedBrokerCount;

  double get profitLoss => totalPnlOverride ?? (currentValue - totalInvested);

  double get returnPercent =>
      totalInvested == 0 ? 0.0 : (profitLoss / totalInvested) * 100;

  bool get isProfit => profitLoss >= 0;

  bool get isDayPositive => dayChangeAmount >= 0;
}

/// Concise open/recent position item displayed on the Dashboard `My Positions` section.
@immutable
class DashboardPositionItem {
  const DashboardPositionItem({
    required this.id,
    required this.tradingSymbol,
    required this.exchangeCode,
    required this.productType,
    required this.netQuantity,
    required this.averagePrice,
    required this.lastMarketPrice,
    required this.realizedPnl,
    required this.unrealizedPnl,
    this.brokerCode,
  });

  final String id;
  final String tradingSymbol;
  final String exchangeCode;
  final String productType;
  final int netQuantity;
  final double averagePrice;
  final double lastMarketPrice;
  final double realizedPnl;
  final double unrealizedPnl;
  final String? brokerCode;

  double get totalPnl => realizedPnl + unrealizedPnl;
}

/// Asset categories used for allocation breakdown and charting.
enum AssetCategoryId {
  domesticEquities,
  mutualFundsEtfs,
  fixedIncomeBonds,
  goldCommodities,
  cashLiquid,
}

/// Single asset allocation slice with percentage and INR valuation.
@immutable
class AssetAllocationItem {
  const AssetAllocationItem({
    required this.id,
    required this.categoryName,
    required this.percentage,
    required this.amount,
    required this.holdingsCount,
  });

  final AssetCategoryId id;
  final String categoryName;
  final double percentage;
  final double amount;
  final int holdingsCount;
}

/// Compact benchmark index snapshot item.
@immutable
class MarketIndexItem {
  const MarketIndexItem({
    required this.symbol,
    required this.name,
    required this.value,
    required this.changeAmount,
    required this.changePercent,
  });

  final String symbol;
  final String name;
  final double value;
  final double changeAmount;
  final double changePercent;

  bool get isPositive => changeAmount >= 0;
}

/// Watchlist preview instrument with genuine price and daily movement.
@immutable
class WatchlistItem {
  const WatchlistItem({
    required this.symbol,
    required this.name,
    required this.exchange,
    required this.sector,
    required this.price,
    required this.dayChangeAmount,
    required this.dayChangePercent,
    this.hasQuote = true,
  });

  final String symbol;
  final String name;
  final String exchange;
  final String sector;
  final double price;
  final double dayChangeAmount;
  final double dayChangePercent;
  final bool hasQuote;

  bool get isPositive => hasQuote && dayChangeAmount >= 0;
}

/// Supported activity transaction categories.
enum ActivityType {
  suggestion('Recommendation'),
  execution('Execution'),
  buy('Buy'),
  sip('SIP'),
  dividend('Dividend'),
  sell('Sell');

  const ActivityType(this.label);

  final String label;
}

/// Concise investment activity entry for the Recent Activity section.
@immutable
class ActivityTransaction {
  const ActivityTransaction({
    required this.id,
    required this.type,
    required this.instrumentName,
    required this.instrumentSymbol,
    required this.dateLabel,
    this.amount,
    required this.quantityLabel,
    required this.statusLabel,
    this.timestamp,
  });

  final String id;
  final ActivityType type;
  final String instrumentName;
  final String instrumentSymbol;
  final String dateLabel;
  final double? amount;
  final String quantityLabel;
  final String statusLabel;
  final DateTime? timestamp;
}

/// Complete snapshot rendered by the User Dashboard.
@immutable
class UserDashboardSnapshot {
  const UserDashboardSnapshot({
    required this.dataNotice,
    required this.summary,
    required this.performanceByTimeframe,
    required this.allocations,
    required this.marketIndices,
    required this.watchlist,
    required this.recentActivity,
    this.positions = const <DashboardPositionItem>[],
    this.isDemo = false,
    this.dataSourceLabel,
    this.errorMessage,
  });

  final String dataNotice;
  final PortfolioSummary summary;
  final Map<PerformanceTimeframe, PerformanceSeries> performanceByTimeframe;
  final List<AssetAllocationItem> allocations;
  final List<MarketIndexItem> marketIndices;
  final List<WatchlistItem> watchlist;
  final List<ActivityTransaction> recentActivity;
  final List<DashboardPositionItem> positions;
  final bool isDemo;
  final String? dataSourceLabel;
  final String? errorMessage;

  double get totalAllocationPercent => allocations.fold<double>(
    0.0,
    (double sum, AssetAllocationItem item) => sum + item.percentage,
  );

  double get totalAllocationAmount => allocations.fold<double>(
    0.0,
    (double sum, AssetAllocationItem item) => sum + item.amount,
  );

  PerformanceSeries seriesFor(PerformanceTimeframe timeframe) {
    final direct = performanceByTimeframe[timeframe];
    if (direct != null) return direct;
    if (performanceByTimeframe.isNotEmpty) {
      return performanceByTimeframe.values.first;
    }
    return PerformanceSeries(
      timeframe: timeframe,
      points: const <PerformancePoint>[],
    );
  }

  UserDashboardSnapshot copyWith({
    String? dataNotice,
    PortfolioSummary? summary,
    Map<PerformanceTimeframe, PerformanceSeries>? performanceByTimeframe,
    List<AssetAllocationItem>? allocations,
    List<MarketIndexItem>? marketIndices,
    List<WatchlistItem>? watchlist,
    List<ActivityTransaction>? recentActivity,
    List<DashboardPositionItem>? positions,
    bool? isDemo,
    String? dataSourceLabel,
    String? errorMessage,
  }) {
    return UserDashboardSnapshot(
      dataNotice: dataNotice ?? this.dataNotice,
      summary: summary ?? this.summary,
      performanceByTimeframe:
          performanceByTimeframe ?? this.performanceByTimeframe,
      allocations: allocations ?? this.allocations,
      marketIndices: marketIndices ?? this.marketIndices,
      watchlist: watchlist ?? this.watchlist,
      recentActivity: recentActivity ?? this.recentActivity,
      positions: positions ?? this.positions,
      isDemo: isDemo ?? this.isDemo,
      dataSourceLabel: dataSourceLabel ?? this.dataSourceLabel,
      errorMessage: errorMessage ?? this.errorMessage,
    );
  }
}
