import 'package:flutter/foundation.dart';

/// Market session / data feed status.
enum MarketSessionStatus {
  liveFeed('Market Feed', 'Backend market data'),
  unavailable('Feed Unavailable', 'No market feed available'),
  simulatedOpen('Market Open (Demo)', 'Simulated intraday feed'),
  simulatedClosed('Market Closed (Demo)', 'Simulated closing quotes'),
  simulatedPreOpen('Pre-Open (Demo)', 'Simulated pre-open session');

  const MarketSessionStatus(this.label, this.subtitle);

  final String label;
  final String subtitle;
}

/// High-level instrument categories aligned with Backend `Instrument.InstrumentType`.
enum InstrumentCategory {
  equity('Equities', 'EQ'),
  marketIndex('Indices', 'INDEX'),
  futures('Futures', 'FUT'),
  options('Options', 'OPT');

  const InstrumentCategory(this.label, this.shortCode);

  final String label;
  final String shortCode;
}

/// Supported chart timeframes for instrument detail & OHLC candlestick inspection.
enum ChartTimeframe {
  oneDay('1D', '5m', 'Intraday (5m candles)'),
  oneWeek('1W', '15m', 'Past 1 week (15m candles)'),
  oneMonth('1M', '1h', 'Past 1 month (1h candles)'),
  threeMonths('3M', '1d', 'Past 3 months (daily candles)'),
  oneYear('1Y', '1d', 'Past 1 year (daily candles)');

  const ChartTimeframe(this.label, this.backendInterval, this.description);

  final String label;
  final String backendInterval;
  final String description;
}

/// Benchmark index quote (e.g. NIFTY 50, SENSEX, NIFTY BANK).
@immutable
class MarketIndexQuote {
  const MarketIndexQuote({
    required this.symbol,
    required this.name,
    required this.exchangeCode,
    required this.lastValue,
    required this.changeAmount,
    required this.changePercent,
    this.updatedAt,
    this.isSimulated = false,
  });

  final String symbol;
  final String name;
  final String exchangeCode;
  final double lastValue;
  final double changeAmount;
  final double changePercent;
  final DateTime? updatedAt;
  final bool isSimulated;

  bool get isPositive => changeAmount >= 0;
}

/// Canonical broker-independent tradable instrument with quote fields.
///
/// Mirrors Backend `InstrumentSerializer` + `MarketQuotesView` response fields.
@immutable
class MarketInstrument {
  const MarketInstrument({
    required this.id,
    required this.tradingSymbol,
    required this.underlyingSymbol,
    required this.name,
    required this.exchangeCode,
    required this.supportedExchanges,
    required this.category,
    required this.instrumentType,
    required this.segment,
    required this.sector,
    required this.lastPrice,
    required this.openPrice,
    required this.highPrice,
    required this.lowPrice,
    required this.previousClose,
    required this.volume,
    this.lotSize = 1,
    this.tickSize = 0.05,
    this.expiryDate,
    this.strikePrice,
    this.optionType,
    this.bidPrice,
    this.askPrice,
    this.week52High,
    this.week52Low,
    this.provider,
    this.quoteTimestamp,
    this.quoteStale = false,
    this.hasQuote = true,
    this.isSimulated = false,
  });

  final int id;
  final String tradingSymbol;
  final String underlyingSymbol;
  final String name;
  final String exchangeCode;
  final List<String> supportedExchanges;
  final InstrumentCategory category;
  final String instrumentType;
  final String segment;
  final String sector;
  final double lastPrice;
  final double openPrice;
  final double highPrice;
  final double lowPrice;
  final double previousClose;
  final int volume;
  final int lotSize;
  final double tickSize;
  final String? expiryDate;
  final double? strikePrice;
  final String? optionType;
  final double? bidPrice;
  final double? askPrice;
  final double? week52High;
  final double? week52Low;
  final String? provider;
  final DateTime? quoteTimestamp;
  final bool quoteStale;
  final bool hasQuote;
  final bool isSimulated;

  bool get hasDayChange => hasQuote && previousClose > 0;

  double get changeAmount =>
      hasQuote && previousClose > 0 ? lastPrice - previousClose : 0.0;

  double get changePercent => (!hasQuote || previousClose == 0)
      ? 0.0
      : (changeAmount / previousClose) * 100;

  bool get isPositive => changeAmount >= 0;

  bool get isDerivative =>
      category == InstrumentCategory.futures ||
      category == InstrumentCategory.options;

  bool get isTradableEquity => category == InstrumentCategory.equity;
}

/// Single OHLCV candlestick entry.
@immutable
class OhlcCandle {
  const OhlcCandle({
    required this.timestamp,
    required this.label,
    required this.open,
    required this.high,
    required this.low,
    required this.close,
    required this.volume,
    this.source,
    this.isSimulated = false,
  });

  final DateTime timestamp;
  final String label;
  final double open;
  final double high;
  final double low;
  final double close;
  final int volume;
  final String? source;
  final bool isSimulated;

  bool get isBullish => close >= open;
}

/// Computed technical indicators matching Backend `marketdata/services.py`.
@immutable
class TechnicalIndicatorSnapshot {
  const TechnicalIndicatorSnapshot({
    required this.timeframe,
    required this.sma14,
    required this.ema14,
    required this.rsi14,
    this.isSimulated = false,
  });

  final ChartTimeframe timeframe;
  final double sma14;
  final double ema14;
  final double rsi14;
  final bool isSimulated;

  String get rsiInterpretation {
    if (rsi14 >= 70) return 'Overbought zone (>= 70)';
    if (rsi14 <= 30) return 'Oversold zone (<= 30)';
    return 'Neutral momentum (30 - 70)';
  }
}

/// Historical OHLC chart payload for an instrument and timeframe.
@immutable
class InstrumentChartData {
  const InstrumentChartData({
    required this.tradingSymbol,
    required this.timeframe,
    required this.candles,
    required this.indicators,
    this.isSimulated = false,
    this.errorMessage,
  });

  final String tradingSymbol;
  final ChartTimeframe timeframe;
  final List<OhlcCandle> candles;
  final TechnicalIndicatorSnapshot? indicators;
  final bool isSimulated;
  final String? errorMessage;
}

/// Aggregated Markets workspace snapshot.
@immutable
class MarketOverviewData {
  const MarketOverviewData({
    required this.status,
    required this.statusNote,
    required this.indices,
    required this.instruments,
    required this.topGainers,
    required this.topLosers,
    required this.mostActive,
    this.providerLabel,
    this.errorMessage,
    this.isSimulated = false,
  });

  final MarketSessionStatus status;
  final String statusNote;
  final List<MarketIndexQuote> indices;
  final List<MarketInstrument> instruments;
  final List<MarketInstrument> topGainers;
  final List<MarketInstrument> topLosers;
  final List<MarketInstrument> mostActive;
  final String? providerLabel;
  final String? errorMessage;
  final bool isSimulated;
}
