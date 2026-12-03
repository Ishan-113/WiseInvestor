import 'dart:math' as math;

import '../models/market_models.dart';

/// Repository abstraction for market indices, instruments, quotes, and candles.
///
/// Future Backend Integration Boundary:
/// - `GET /api/v1/market/indices/` -> [fetchOverview]
/// - `GET /api/v1/instruments/` + `GET /api/v1/market/quotes/` -> [searchInstruments]
/// - `GET /api/v1/market/candles/?instrument_id=&timeframe=` -> [fetchChartData]
abstract class MarketRepository {
  MarketOverviewData getInitialOverview();

  Future<MarketOverviewData> fetchOverview();

  List<MarketInstrument> getAllInstruments();

  MarketInstrument? findBySymbol(String symbol);

  List<MarketInstrument> searchInstruments({
    String query = '',
    InstrumentCategory? category,
  });

  InstrumentChartData getChartData(
    String tradingSymbol,
    ChartTimeframe timeframe,
  );

  Future<InstrumentChartData> fetchChartData(
    String tradingSymbol,
    ChartTimeframe timeframe,
  );
}

/// Deterministic mock implementation supplying clearly labelled simulated
/// Indian market data (NSE/BSE/NFO) for Phase 7 + 8 frontend development.
class MockMarketRepository implements MarketRepository {
  const MockMarketRepository({this.simulatedDelay = Duration.zero});

  final Duration simulatedDelay;

  static final List<MarketIndexQuote> _indices = <MarketIndexQuote>[
    const MarketIndexQuote(
      symbol: 'NIFTY 50',
      name: 'NSE Benchmark Index (Simulated)',
      exchangeCode: 'NSE',
      lastValue: 24185.40,
      changeAmount: 163.20,
      changePercent: 0.68,
    ),
    const MarketIndexQuote(
      symbol: 'SENSEX',
      name: 'BSE 30 Benchmark (Simulated)',
      exchangeCode: 'BSE',
      lastValue: 79642.15,
      changeAmount: 427.60,
      changePercent: 0.54,
    ),
    const MarketIndexQuote(
      symbol: 'NIFTY BANK',
      name: 'NSE Banking Index (Simulated)',
      exchangeCode: 'NSE',
      lastValue: 51910.80,
      changeAmount: -114.50,
      changePercent: -0.22,
    ),
  ];

  static final List<MarketInstrument> _instruments = <MarketInstrument>[
    const MarketInstrument(
      id: 1,
      tradingSymbol: 'RELIANCE',
      isSimulated: true,
      underlyingSymbol: 'RELIANCE',
      name: 'Reliance Industries Ltd.',
      exchangeCode: 'NSE',
      supportedExchanges: <String>['NSE', 'BSE'],
      category: InstrumentCategory.equity,
      instrumentType: 'EQ',
      segment: 'EQUITY',
      sector: 'Energy & Retail',
      lastPrice: 2948.50,
      openPrice: 2912.00,
      highPrice: 2962.40,
      lowPrice: 2904.10,
      previousClose: 2907.25,
      volume: 6842190,
      lotSize: 1,
      tickSize: 0.05,
      bidPrice: 2948.35,
      askPrice: 2948.65,
      week52High: 3217.60,
      week52Low: 2365.00,
    ),
    const MarketInstrument(
      id: 2,
      tradingSymbol: 'TCS',
      isSimulated: true,
      underlyingSymbol: 'TCS',
      name: 'Tata Consultancy Services Ltd.',
      exchangeCode: 'NSE',
      supportedExchanges: <String>['NSE', 'BSE'],
      category: InstrumentCategory.equity,
      instrumentType: 'EQ',
      segment: 'EQUITY',
      sector: 'IT Services',
      lastPrice: 4112.00,
      openPrice: 4084.00,
      highPrice: 4129.80,
      lowPrice: 4072.50,
      previousClose: 4077.35,
      volume: 2418500,
      lotSize: 1,
      tickSize: 0.05,
      bidPrice: 4111.75,
      askPrice: 4112.25,
      week52High: 4592.25,
      week52Low: 3591.50,
    ),
    const MarketInstrument(
      id: 3,
      tradingSymbol: 'HDFCBANK',
      isSimulated: true,
      underlyingSymbol: 'HDFCBANK',
      name: 'HDFC Bank Ltd.',
      exchangeCode: 'NSE',
      supportedExchanges: <String>['NSE', 'BSE'],
      category: InstrumentCategory.equity,
      instrumentType: 'EQ',
      segment: 'EQUITY',
      sector: 'Private Banking',
      lastPrice: 1724.60,
      openPrice: 1734.00,
      highPrice: 1739.50,
      lowPrice: 1718.20,
      previousClose: 1732.90,
      volume: 11420800,
      lotSize: 1,
      tickSize: 0.05,
      bidPrice: 1724.50,
      askPrice: 1724.75,
      week52High: 1794.00,
      week52Low: 1363.55,
    ),
    const MarketInstrument(
      id: 4,
      tradingSymbol: 'INFY',
      isSimulated: true,
      underlyingSymbol: 'INFY',
      name: 'Infosys Ltd.',
      exchangeCode: 'NSE',
      supportedExchanges: <String>['NSE', 'BSE'],
      category: InstrumentCategory.equity,
      instrumentType: 'EQ',
      segment: 'EQUITY',
      sector: 'IT Services',
      lastPrice: 1862.40,
      openPrice: 1844.00,
      highPrice: 1871.90,
      lowPrice: 1840.25,
      previousClose: 1841.30,
      volume: 5392400,
      lotSize: 1,
      tickSize: 0.05,
      bidPrice: 1862.25,
      askPrice: 1862.55,
      week52High: 1991.45,
      week52Low: 1358.35,
    ),
    const MarketInstrument(
      id: 5,
      tradingSymbol: 'ICICIBANK',
      isSimulated: true,
      underlyingSymbol: 'ICICIBANK',
      name: 'ICICI Bank Ltd.',
      exchangeCode: 'NSE',
      supportedExchanges: <String>['NSE', 'BSE'],
      category: InstrumentCategory.equity,
      instrumentType: 'EQ',
      segment: 'EQUITY',
      sector: 'Private Banking',
      lastPrice: 1296.80,
      openPrice: 1281.00,
      highPrice: 1304.20,
      lowPrice: 1277.40,
      previousClose: 1273.50,
      volume: 9184320,
      lotSize: 1,
      tickSize: 0.05,
      bidPrice: 1296.70,
      askPrice: 1296.95,
      week52High: 1362.35,
      week52Low: 985.50,
    ),
    const MarketInstrument(
      id: 6,
      tradingSymbol: 'SBIN',
      isSimulated: true,
      underlyingSymbol: 'SBIN',
      name: 'State Bank of India',
      exchangeCode: 'NSE',
      supportedExchanges: <String>['NSE', 'BSE'],
      category: InstrumentCategory.equity,
      instrumentType: 'EQ',
      segment: 'EQUITY',
      sector: 'Public Banking',
      lastPrice: 822.35,
      openPrice: 834.00,
      highPrice: 836.50,
      lowPrice: 817.80,
      previousClose: 833.40,
      volume: 13840100,
      lotSize: 1,
      tickSize: 0.05,
      bidPrice: 822.25,
      askPrice: 822.45,
      week52High: 912.00,
      week52Low: 600.65,
    ),
    const MarketInstrument(
      id: 7,
      tradingSymbol: 'ITC',
      isSimulated: true,
      underlyingSymbol: 'ITC',
      name: 'ITC Ltd.',
      exchangeCode: 'NSE',
      supportedExchanges: <String>['NSE', 'BSE'],
      category: InstrumentCategory.equity,
      instrumentType: 'EQ',
      segment: 'EQUITY',
      sector: 'FMCG & Consumer',
      lastPrice: 478.90,
      openPrice: 474.10,
      highPrice: 481.20,
      lowPrice: 472.60,
      previousClose: 473.40,
      volume: 10240500,
      lotSize: 1,
      tickSize: 0.05,
      bidPrice: 478.80,
      askPrice: 479.00,
      week52High: 528.50,
      week52Low: 399.35,
    ),
    const MarketInstrument(
      id: 8,
      tradingSymbol: 'BHARTIARTL',
      isSimulated: true,
      underlyingSymbol: 'BHARTIARTL',
      name: 'Bharti Airtel Ltd.',
      exchangeCode: 'NSE',
      supportedExchanges: <String>['NSE', 'BSE'],
      category: InstrumentCategory.equity,
      instrumentType: 'EQ',
      segment: 'EQUITY',
      sector: 'Telecom',
      lastPrice: 1648.75,
      openPrice: 1621.00,
      highPrice: 1656.40,
      lowPrice: 1618.00,
      previousClose: 1612.80,
      volume: 4912300,
      lotSize: 1,
      tickSize: 0.05,
      bidPrice: 1648.60,
      askPrice: 1648.90,
      week52High: 1779.00,
      week52Low: 960.00,
    ),
    const MarketInstrument(
      id: 9,
      tradingSymbol: 'LT',
      isSimulated: true,
      underlyingSymbol: 'LT',
      name: 'Larsen & Toubro Ltd.',
      exchangeCode: 'NSE',
      supportedExchanges: <String>['NSE', 'BSE'],
      category: InstrumentCategory.equity,
      instrumentType: 'EQ',
      segment: 'EQUITY',
      sector: 'Infrastructure',
      lastPrice: 3618.20,
      openPrice: 3660.00,
      highPrice: 3668.00,
      lowPrice: 3604.50,
      previousClose: 3665.10,
      volume: 1984200,
      lotSize: 1,
      tickSize: 0.05,
      bidPrice: 3618.00,
      askPrice: 3618.45,
      week52High: 3963.50,
      week52Low: 3175.00,
    ),
    const MarketInstrument(
      id: 10,
      tradingSymbol: 'NIFTYBEES',
      isSimulated: true,
      underlyingSymbol: 'NIFTY 50',
      name: 'Nippon India ETF Nifty 50 BeES',
      exchangeCode: 'NSE',
      supportedExchanges: <String>['NSE', 'BSE'],
      category: InstrumentCategory.equity,
      instrumentType: 'EQ',
      segment: 'ETF',
      sector: 'Index ETF',
      lastPrice: 268.40,
      openPrice: 266.90,
      highPrice: 269.10,
      lowPrice: 266.20,
      previousClose: 266.62,
      volume: 3250400,
      lotSize: 1,
      tickSize: 0.01,
      bidPrice: 268.38,
      askPrice: 268.42,
      week52High: 289.90,
      week52Low: 218.50,
    ),
    const MarketInstrument(
      id: 11,
      tradingSymbol: 'NIFTY 50',
      isSimulated: true,
      underlyingSymbol: 'NIFTY',
      name: 'NIFTY 50 Benchmark Index',
      exchangeCode: 'NSE',
      supportedExchanges: <String>['NSE'],
      category: InstrumentCategory.marketIndex,
      instrumentType: 'INDEX',
      segment: 'INDICES',
      sector: 'Broad Market Index',
      lastPrice: 24185.40,
      openPrice: 24075.00,
      highPrice: 24230.65,
      lowPrice: 24041.20,
      previousClose: 24022.20,
      volume: 0,
      lotSize: 75,
      tickSize: 0.05,
      week52High: 26277.35,
      week52Low: 21137.20,
    ),
    const MarketInstrument(
      id: 12,
      tradingSymbol: 'SENSEX',
      isSimulated: true,
      underlyingSymbol: 'SENSEX',
      name: 'S&P BSE SENSEX Index',
      exchangeCode: 'BSE',
      supportedExchanges: <String>['BSE'],
      category: InstrumentCategory.marketIndex,
      instrumentType: 'INDEX',
      segment: 'INDICES',
      sector: 'Broad Market Index',
      lastPrice: 79642.15,
      openPrice: 79310.00,
      highPrice: 79795.40,
      lowPrice: 79245.10,
      previousClose: 79214.55,
      volume: 0,
      lotSize: 10,
      tickSize: 0.05,
      week52High: 85978.25,
      week52Low: 70001.60,
    ),
    const MarketInstrument(
      id: 13,
      tradingSymbol: 'NIFTY BANK',
      isSimulated: true,
      underlyingSymbol: 'BANKNIFTY',
      name: 'NIFTY Bank Sector Index',
      exchangeCode: 'NSE',
      supportedExchanges: <String>['NSE'],
      category: InstrumentCategory.marketIndex,
      instrumentType: 'INDEX',
      segment: 'INDICES',
      sector: 'Banking Index',
      lastPrice: 51910.80,
      openPrice: 52040.00,
      highPrice: 52180.50,
      lowPrice: 51785.00,
      previousClose: 52025.30,
      volume: 0,
      lotSize: 30,
      tickSize: 0.05,
      week52High: 54467.35,
      week52Low: 44429.00,
    ),
    const MarketInstrument(
      id: 14,
      tradingSymbol: 'NIFTY26DECFUT',
      isSimulated: true,
      underlyingSymbol: 'NIFTY',
      name: 'NIFTY Dec 2026 Futures',
      exchangeCode: 'NFO',
      supportedExchanges: <String>['NFO'],
      category: InstrumentCategory.futures,
      instrumentType: 'FUT',
      segment: 'FNO',
      sector: 'Index Derivatives',
      lastPrice: 24264.00,
      openPrice: 24150.00,
      highPrice: 24310.50,
      lowPrice: 24118.00,
      previousClose: 24098.40,
      volume: 8942100,
      lotSize: 75,
      tickSize: 0.05,
      expiryDate: '2026-12-31',
    ),
    const MarketInstrument(
      id: 15,
      tradingSymbol: 'NIFTY26DEC24200CE',
      isSimulated: true,
      underlyingSymbol: 'NIFTY',
      name: 'NIFTY Dec 24200 Call',
      exchangeCode: 'NFO',
      supportedExchanges: <String>['NFO'],
      category: InstrumentCategory.options,
      instrumentType: 'CE',
      segment: 'FNO',
      sector: 'Index Options',
      lastPrice: 248.50,
      openPrice: 218.00,
      highPrice: 262.40,
      lowPrice: 211.25,
      previousClose: 214.10,
      volume: 24810500,
      lotSize: 75,
      tickSize: 0.05,
      expiryDate: '2026-12-31',
      strikePrice: 24200,
      optionType: 'CE',
    ),
    const MarketInstrument(
      id: 16,
      tradingSymbol: 'NIFTY26DEC24500CE',
      isSimulated: true,
      underlyingSymbol: 'NIFTY',
      name: 'NIFTY Dec 24500 Call',
      exchangeCode: 'NFO',
      supportedExchanges: <String>['NFO'],
      category: InstrumentCategory.options,
      instrumentType: 'CE',
      segment: 'FNO',
      sector: 'Index Options',
      lastPrice: 124.75,
      openPrice: 112.00,
      highPrice: 134.80,
      lowPrice: 108.40,
      previousClose: 109.90,
      volume: 19450200,
      lotSize: 75,
      tickSize: 0.05,
      expiryDate: '2026-12-31',
      strikePrice: 24500,
      optionType: 'CE',
    ),
    const MarketInstrument(
      id: 17,
      tradingSymbol: 'NIFTY26DEC24000PE',
      isSimulated: true,
      underlyingSymbol: 'NIFTY',
      name: 'NIFTY Dec 24000 Put',
      exchangeCode: 'NFO',
      supportedExchanges: <String>['NFO'],
      category: InstrumentCategory.options,
      instrumentType: 'PE',
      segment: 'FNO',
      sector: 'Index Options',
      lastPrice: 168.40,
      openPrice: 186.00,
      highPrice: 192.30,
      lowPrice: 161.10,
      previousClose: 189.20,
      volume: 17630900,
      lotSize: 75,
      tickSize: 0.05,
      expiryDate: '2026-12-31',
      strikePrice: 24000,
      optionType: 'PE',
    ),
    const MarketInstrument(
      id: 18,
      tradingSymbol: 'BANKNIFTY26DEC52000PE',
      isSimulated: true,
      underlyingSymbol: 'BANKNIFTY',
      name: 'BANKNIFTY Dec 52000 Put',
      exchangeCode: 'NFO',
      supportedExchanges: <String>['NFO'],
      category: InstrumentCategory.options,
      instrumentType: 'PE',
      segment: 'FNO',
      sector: 'Index Options',
      lastPrice: 412.60,
      openPrice: 382.00,
      highPrice: 438.90,
      lowPrice: 376.40,
      previousClose: 388.10,
      volume: 11420300,
      lotSize: 30,
      tickSize: 0.05,
      expiryDate: '2026-12-31',
      strikePrice: 52000,
      optionType: 'PE',
    ),
  ];

  @override
  MarketOverviewData getInitialOverview() {
    final equitiesAndDerivatives = _instruments
        .where((i) => i.category != InstrumentCategory.marketIndex)
        .toList(growable: false);

    final gainers =
        equitiesAndDerivatives.where((i) => i.changePercent > 0).toList()
          ..sort((a, b) => b.changePercent.compareTo(a.changePercent));

    final losers =
        equitiesAndDerivatives.where((i) => i.changePercent < 0).toList()
          ..sort((a, b) => a.changePercent.compareTo(b.changePercent));

    final active = equitiesAndDerivatives.toList()
      ..sort((a, b) => b.volume.compareTo(a.volume));

    return MarketOverviewData(
      status: MarketSessionStatus.simulatedClosed,
      statusNote: 'Simulated closing market snapshot (Demo Data — not live exchange quotes).',
      indices: List<MarketIndexQuote>.unmodifiable(
        _indices
            .map(
              (i) => MarketIndexQuote(
                symbol: i.symbol,
                name: i.name,
                exchangeCode: i.exchangeCode,
                lastValue: i.lastValue,
                changeAmount: i.changeAmount,
                changePercent: i.changePercent,
                isSimulated: true,
              ),
            )
            .toList(growable: false),
      ),
      instruments: List<MarketInstrument>.unmodifiable(_instruments),
      topGainers: List<MarketInstrument>.unmodifiable(gainers.take(4)),
      topLosers: List<MarketInstrument>.unmodifiable(losers.take(4)),
      mostActive: List<MarketInstrument>.unmodifiable(active.take(5)),
      isSimulated: true,
    );
  }

  @override
  Future<MarketOverviewData> fetchOverview() async {
    if (simulatedDelay > Duration.zero) {
      await Future<void>.delayed(simulatedDelay);
    }
    return getInitialOverview();
  }

  @override
  List<MarketInstrument> getAllInstruments() =>
      List<MarketInstrument>.unmodifiable(_instruments);

  @override
  MarketInstrument? findBySymbol(String symbol) {
    final normalized = symbol.trim().toUpperCase();
    for (final inst in _instruments) {
      if (inst.tradingSymbol.toUpperCase() == normalized) {
        return inst;
      }
    }
    return null;
  }

  @override
  List<MarketInstrument> searchInstruments({
    String query = '',
    InstrumentCategory? category,
  }) {
    final q = query.trim().toLowerCase();
    return _instruments
        .where((inst) {
          if (category != null) {
            if (category == InstrumentCategory.futures ||
                category == InstrumentCategory.options) {
              if (inst.category != category) return false;
            } else if (inst.category != category) {
              return false;
            }
          }
          if (q.isEmpty) return true;
          return inst.tradingSymbol.toLowerCase().contains(q) ||
              inst.name.toLowerCase().contains(q) ||
              inst.underlyingSymbol.toLowerCase().contains(q) ||
              inst.sector.toLowerCase().contains(q);
        })
        .toList(growable: false);
  }

  @override
  InstrumentChartData getChartData(
    String tradingSymbol,
    ChartTimeframe timeframe,
  ) {
    final inst = findBySymbol(tradingSymbol) ?? _instruments.first;
    final candles = _generateDeterministicCandles(inst, timeframe);
    final indicators = _computeIndicators(candles, timeframe);
    return InstrumentChartData(
      tradingSymbol: inst.tradingSymbol,
      timeframe: timeframe,
      candles: candles,
      indicators: indicators,
      isSimulated: true,
    );
  }

  @override
  Future<InstrumentChartData> fetchChartData(
    String tradingSymbol,
    ChartTimeframe timeframe,
  ) async {
    if (simulatedDelay > Duration.zero) {
      await Future<void>.delayed(simulatedDelay);
    }
    return getChartData(tradingSymbol, timeframe);
  }

  List<OhlcCandle> _generateDeterministicCandles(
    MarketInstrument inst,
    ChartTimeframe timeframe,
  ) {
    final count = switch (timeframe) {
      ChartTimeframe.oneDay => 24,
      ChartTimeframe.oneWeek => 28,
      ChartTimeframe.oneMonth => 30,
      ChartTimeframe.threeMonths => 36,
      ChartTimeframe.oneYear => 40,
    };

    final step = switch (timeframe) {
      ChartTimeframe.oneDay => const Duration(minutes: 15),
      ChartTimeframe.oneWeek => const Duration(hours: 4),
      ChartTimeframe.oneMonth => const Duration(days: 1),
      ChartTimeframe.threeMonths => const Duration(days: 2),
      ChartTimeframe.oneYear => const Duration(days: 9),
    };

    final seed = inst.id * 37 + timeframe.index * 13;
    final volatility = switch (timeframe) {
      ChartTimeframe.oneDay => 0.0045,
      ChartTimeframe.oneWeek => 0.0085,
      ChartTimeframe.oneMonth => 0.012,
      ChartTimeframe.threeMonths => 0.018,
      ChartTimeframe.oneYear => 0.025,
    };

    final endTs = DateTime(2026, 12, 1, 15, 30);
    final targetEnd = inst.lastPrice;
    final rawCloses = <double>[];

    // Generate deterministic wave ending cleanly at inst.lastPrice.
    final startFactor = switch (timeframe) {
      ChartTimeframe.oneDay =>
        inst.previousClose == 0 ? 1.0 : inst.previousClose / inst.lastPrice,
      ChartTimeframe.oneWeek => inst.isPositive ? 0.984 : 1.014,
      ChartTimeframe.oneMonth => inst.isPositive ? 0.958 : 1.028,
      ChartTimeframe.threeMonths => 0.915,
      ChartTimeframe.oneYear => 0.845,
    };

    var cursor = targetEnd * startFactor;
    for (var i = 0; i < count; i++) {
      final progress = i / math.max(1, count - 1);
      final targetAtProgress =
          (targetEnd * startFactor) * (1 - progress) + targetEnd * progress;
      final wave = math.sin((i + seed) * 0.65) * volatility * targetEnd * 0.45;
      cursor = i == count - 1 ? targetEnd : targetAtProgress + wave;
      rawCloses.add(math.max(inst.tickSize, cursor));
    }

    final candles = <OhlcCandle>[];
    for (var i = 0; i < count; i++) {
      final ts = endTs.subtract(step * (count - 1 - i));
      final prevClose = i == 0
          ? rawCloses.first * (inst.isPositive ? 0.996 : 1.004)
          : rawCloses[i - 1];
      final close = _roundToTick(rawCloses[i], inst.tickSize);
      final open = _roundToTick(
        prevClose + math.cos((i + seed) * 0.9) * targetEnd * volatility * 0.12,
        inst.tickSize,
      );
      final spread = math.max(
        inst.tickSize * 2,
        (close - open).abs() * 0.65 + targetEnd * volatility * 0.25,
      );
      final high = _roundToTick(math.max(open, close) + spread, inst.tickSize);
      final low = _roundToTick(
        math.max(inst.tickSize, math.min(open, close) - spread * 0.9),
        inst.tickSize,
      );
      final baseVol = inst.volume > 0 ? inst.volume ~/ count : 150000;
      final vol = math.max(
        100,
        (baseVol * (0.75 + ((i * 7 + seed) % 11) * 0.06)).round(),
      );

      candles.add(
        OhlcCandle(
          timestamp: ts,
          label: _formatCandleLabel(ts, timeframe),
          open: open,
          high: high,
          low: low,
          close: close,
          volume: vol,
          isSimulated: true,
        ),
      );
    }

    return List<OhlcCandle>.unmodifiable(candles);
  }

  TechnicalIndicatorSnapshot? _computeIndicators(
    List<OhlcCandle> candles,
    ChartTimeframe timeframe,
  ) {
    if (candles.length < 14) return null;
    final closes = candles.map((c) => c.close).toList(growable: false);

    // SMA-14 (matching Backend marketdata/services.py)
    final smaSlice = closes.sublist(closes.length - 14);
    final sma14 = smaSlice.reduce((a, b) => a + b) / 14;

    // EMA-14
    const k = 2.0 / (14 + 1);
    var ema14 = closes.first;
    for (var i = 1; i < closes.length; i++) {
      ema14 = (closes[i] * k) + (ema14 * (1 - k));
    }

    // RSI-14
    var gainSum = 0.0;
    var lossSum = 0.0;
    for (var i = closes.length - 14; i < closes.length; i++) {
      final diff = closes[i] - closes[i - 1];
      if (diff >= 0) {
        gainSum += diff;
      } else {
        lossSum += diff.abs();
      }
    }
    final avgGain = gainSum / 14;
    final avgLoss = lossSum / 14;
    final double rsi14;
    if (avgLoss == 0) {
      rsi14 = 100.0;
    } else {
      final rs = avgGain / avgLoss;
      rsi14 = 100.0 - (100.0 / (1.0 + rs));
    }

    return TechnicalIndicatorSnapshot(
      timeframe: timeframe,
      sma14: double.parse(sma14.toStringAsFixed(2)),
      ema14: double.parse(ema14.toStringAsFixed(2)),
      rsi14: double.parse(rsi14.toStringAsFixed(2)),
      isSimulated: true,
    );
  }

  double _roundToTick(double value, double tickSize) {
    if (tickSize <= 0) return value;
    final rounded = (value / tickSize).round() * tickSize;
    return double.parse(rounded.toStringAsFixed(2));
  }

  String _formatCandleLabel(DateTime ts, ChartTimeframe timeframe) {
    const months = <String>[
      'Jan',
      'Feb',
      'Mar',
      'Apr',
      'May',
      'Jun',
      'Jul',
      'Aug',
      'Sep',
      'Oct',
      'Nov',
      'Dec',
    ];
    if (timeframe == ChartTimeframe.oneDay) {
      final hh = ts.hour.toString().padLeft(2, '0');
      final mm = ts.minute.toString().padLeft(2, '0');
      return '$hh:$mm';
    }
    if (timeframe == ChartTimeframe.oneWeek) {
      final hh = ts.hour.toString().padLeft(2, '0');
      return '${ts.day} ${months[ts.month - 1]} $hh:00';
    }
    return '${ts.day} ${months[ts.month - 1]}';
  }
}

/// Production-path market repository supplying honest empty market data when
/// backend market feeds or broker quote feeds are not connected.
class EmptyMarketRepository implements MarketRepository {
  const EmptyMarketRepository();

  @override
  MarketOverviewData getInitialOverview() => _emptyOverview();

  @override
  Future<MarketOverviewData> fetchOverview() async => _emptyOverview();

  @override
  List<MarketInstrument> getAllInstruments() => const <MarketInstrument>[];

  @override
  MarketInstrument? findBySymbol(String symbol) => null;

  @override
  List<MarketInstrument> searchInstruments({
    String query = '',
    InstrumentCategory? category,
  }) => const <MarketInstrument>[];

  @override
  InstrumentChartData getChartData(
    String tradingSymbol,
    ChartTimeframe timeframe,
  ) => _emptyChart(tradingSymbol, timeframe);

  @override
  Future<InstrumentChartData> fetchChartData(
    String tradingSymbol,
    ChartTimeframe timeframe,
  ) async => _emptyChart(tradingSymbol, timeframe);

  static MarketOverviewData _emptyOverview() {
    return const MarketOverviewData(
      status: MarketSessionStatus.unavailable,
      statusNote: 'Market data will appear once retrieved from the WiseInvestor backend.',
      indices: <MarketIndexQuote>[],
      instruments: <MarketInstrument>[],
      topGainers: <MarketInstrument>[],
      topLosers: <MarketInstrument>[],
      mostActive: <MarketInstrument>[],
      isSimulated: false,
    );
  }

  static InstrumentChartData _emptyChart(String symbol, ChartTimeframe tf) {
    return InstrumentChartData(
      tradingSymbol: symbol,
      timeframe: tf,
      candles: const <OhlcCandle>[],
      indicators: null,
      isSimulated: false,
    );
  }
}
