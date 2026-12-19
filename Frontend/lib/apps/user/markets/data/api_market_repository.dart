import 'package:flutter/foundation.dart';

import '../../../../core/network/api_client.dart';
import '../../shared/api_parsing.dart';
import '../models/market_models.dart';
import 'market_repository.dart';

/// Production market-data repository wired to WiseInvestor Django endpoints:
/// - `GET market/indices/`
/// - `GET instruments/`
/// - `GET market/quotes/?instruments=...`
/// - `GET market/candles/?instrument_id=&timeframe=&limit=`
class ApiMarketRepository extends ChangeNotifier implements MarketRepository {
  ApiMarketRepository({required this._apiClient});

  final ApiClient _apiClient;

  List<MarketIndexQuote> _indices = const <MarketIndexQuote>[];
  List<MarketInstrument> _instruments = const <MarketInstrument>[];
  final Map<String, InstrumentChartData> _chartCache =
      <String, InstrumentChartData>{};
  bool _isLoading = false;
  bool _hasLoaded = false;
  String? _errorMessage;
  String? _providerLabel;

  bool get isLoading => _isLoading;
  bool get hasLoaded => _hasLoaded;
  String? get errorMessage => _errorMessage;
  String? get providerLabel => _providerLabel;

  @override
  MarketOverviewData getInitialOverview() => _buildOverview();

  @override
  Future<MarketOverviewData> fetchOverview() async {
    _isLoading = true;
    _errorMessage = null;
    notifyListeners();

    try {
      final results = await Future.wait<dynamic>(<Future<dynamic>>[
        _apiClient.get('market/indices/'),
        _apiClient.get('instruments/'),
      ]);

      final indices = ApiParsing.extractList(results[0])
          .where((row) => row['provider'] != 'MOCK_FEED')
          .map(_mapIndex)
          .toList(growable: false);
      final rawInstruments = ApiParsing.extractList(results[1]);
      final quoteMap = await _fetchQuotesForInstrumentIds(
        rawInstruments
            .map((row) => ApiParsing.toInt(row['id']))
            .where((id) => id > 0)
            .take(50)
            .toList(growable: false),
      );

      final instruments = rawInstruments
          .map(
            (row) => _mapInstrument(row, quoteMap[ApiParsing.toInt(row['id'])]),
          )
          .toList(growable: false);

      final providers = quoteMap.values
          .map((q) => ApiParsing.nonEmptyString(q['provider']))
          .where((p) => p.isNotEmpty)
          .toSet();

      _indices = indices;
      _instruments = instruments;
      _providerLabel = providers.isEmpty ? null : providers.join(', ');
      _hasLoaded = true;
    } catch (error) {
      _errorMessage = ApiParsing.friendlyError(
        error,
        fallback: 'Unable to load market overview from backend.',
      );
    } finally {
      _isLoading = false;
      notifyListeners();
    }

    return _buildOverview();
  }

  /// Searches the backend instrument catalog (`GET instruments/?search=...`)
  /// and merges live quote records when available.
  Future<List<MarketInstrument>> searchRemote({
    String query = '',
    InstrumentCategory? category,
  }) async {
    final params = <String, String>{};
    if (query.trim().isNotEmpty) {
      params['search'] = query.trim();
    }
    if (category != null) {
      params['instrument_type'] = category.shortCode;
    }

    final raw = await _apiClient.get('instruments/', queryParameters: params);
    final rows = ApiParsing.extractList(raw);
    final quoteMap = await _fetchQuotesForInstrumentIds(
      rows
          .map((row) => ApiParsing.toInt(row['id']))
          .where((id) => id > 0)
          .take(50)
          .toList(growable: false),
    );
    final mapped = rows
        .map(
          (row) => _mapInstrument(row, quoteMap[ApiParsing.toInt(row['id'])]),
        )
        .toList(growable: false);

    // Merge newly discovered instruments into the local catalog cache.
    if (mapped.isNotEmpty) {
      final byId = <int, MarketInstrument>{
        for (final inst in _instruments) inst.id: inst,
      };
      for (final inst in mapped) {
        byId[inst.id] = inst;
      }
      _instruments = byId.values.toList(growable: false);
      notifyListeners();
    }
    return mapped;
  }

  Future<Map<int, Map<String, dynamic>>> _fetchQuotesForInstrumentIds(
    List<int> ids,
  ) async {
    if (ids.isEmpty) return const <int, Map<String, dynamic>>{};
    try {
      final raw = await _apiClient.get(
        'market/quotes/',
        queryParameters: <String, String>{'instruments': ids.join(',')},
      );
      final map = <int, Map<String, dynamic>>{};
      for (final quote in ApiParsing.extractList(raw)) {
        if (quote['provider'] == 'MOCK_FEED') continue;
        final id = ApiParsing.toInt(quote['instrument_id']);
        if (id > 0) map[id] = quote;
      }
      return map;
    } catch (_) {
      // Keep instruments usable even if quote feed fails or is unavailable.
      return const <int, Map<String, dynamic>>{};
    }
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
          if (category != null && inst.category != category) {
            return false;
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
    final key = '${tradingSymbol.toUpperCase()}_${timeframe.backendInterval}';
    return _chartCache[key] ??
        InstrumentChartData(
          tradingSymbol: tradingSymbol,
          timeframe: timeframe,
          candles: const <OhlcCandle>[],
          indicators: null,
          isSimulated: false,
        );
  }

  @override
  Future<InstrumentChartData> fetchChartData(
    String tradingSymbol,
    ChartTimeframe timeframe,
  ) async {
    final key = '${tradingSymbol.toUpperCase()}_${timeframe.backendInterval}';
    try {
      var instrument = findBySymbol(tradingSymbol);
      if (instrument == null) {
        final found = await searchRemote(query: tradingSymbol);
        instrument = found.cast<MarketInstrument?>().firstWhere(
          (i) =>
              i != null &&
              i.tradingSymbol.toUpperCase() == tradingSymbol.toUpperCase(),
          orElse: () => found.isEmpty ? null : found.first,
        );
      }

      if (instrument == null) {
        return InstrumentChartData(
          tradingSymbol: tradingSymbol,
          timeframe: timeframe,
          candles: const <OhlcCandle>[],
          indicators: null,
          isSimulated: false,
          errorMessage: 'Instrument $tradingSymbol not found on backend.',
        );
      }

      final raw = await _apiClient.get(
        'market/candles/',
        queryParameters: <String, String>{
          'instrument_id': instrument.id.toString(),
          'timeframe': timeframe.backendInterval,
          'limit': '60',
        },
      );
      final map = ApiParsing.asMap(raw);
      final candles = ApiParsing.extractList(map['candles'])
          .map((row) => _mapCandle(row, timeframe))
          .toList(growable: false);
      final indicatorsMap = ApiParsing.asMap(map['indicators']);
      final sma = ApiParsing.toNullableDouble(indicatorsMap['sma_14']);
      final ema = ApiParsing.toNullableDouble(indicatorsMap['ema_14']);
      final rsi = ApiParsing.toNullableDouble(indicatorsMap['rsi_14']);
      final indicators = (sma != null && ema != null && rsi != null)
          ? TechnicalIndicatorSnapshot(
              timeframe: timeframe,
              sma14: sma,
              ema14: ema,
              rsi14: rsi,
              isSimulated: false,
            )
          : null;

      final chartData = InstrumentChartData(
        tradingSymbol: ApiParsing.nonEmptyString(
          map['trading_symbol'],
          fallback: instrument.tradingSymbol,
        ),
        timeframe: timeframe,
        candles: candles,
        indicators: indicators,
        isSimulated: false,
      );
      _chartCache[key] = chartData;
      return chartData;
    } catch (error) {
      return InstrumentChartData(
        tradingSymbol: tradingSymbol,
        timeframe: timeframe,
        candles: const <OhlcCandle>[],
        indicators: null,
        isSimulated: false,
        errorMessage: ApiParsing.friendlyError(
          error,
          fallback: 'Unable to load historical candle data.',
        ),
      );
    }
  }

  MarketOverviewData _buildOverview() {
    final tradable = _instruments
        .where((i) => i.category != InstrumentCategory.marketIndex)
        .toList(growable: false);
    final withQuotes = tradable
        .where((i) => i.hasQuote)
        .toList(growable: false);

    final gainers = withQuotes.where((i) => i.changePercent > 0).toList()
      ..sort((a, b) => b.changePercent.compareTo(a.changePercent));
    final losers = withQuotes.where((i) => i.changePercent < 0).toList()
      ..sort((a, b) => a.changePercent.compareTo(b.changePercent));
    final active = withQuotes.where((i) => i.volume > 0).toList()
      ..sort((a, b) => b.volume.compareTo(a.volume));

    final hasData = _indices.isNotEmpty || withQuotes.isNotEmpty;
    final providerNote = _providerLabel == 'MOCK_FEED'
        ? 'Backend feed source: MOCK_FEED (simulated backend quotes until live broker feed is configured).'
        : _providerLabel != null
        ? 'Backend feed source: $_providerLabel'
        : (_hasLoaded
              ? 'Backend market data retrieved.'
              : 'Loading market data from backend...');

    return MarketOverviewData(
      status: hasData
          ? MarketSessionStatus.liveFeed
          : MarketSessionStatus.unavailable,
      statusNote: _errorMessage ?? providerNote,
      indices: List<MarketIndexQuote>.unmodifiable(_indices),
      instruments: List<MarketInstrument>.unmodifiable(_instruments),
      topGainers: List<MarketInstrument>.unmodifiable(gainers.take(4)),
      topLosers: List<MarketInstrument>.unmodifiable(losers.take(4)),
      mostActive: List<MarketInstrument>.unmodifiable(active.take(5)),
      providerLabel: _providerLabel,
      errorMessage: _errorMessage,
      isSimulated: false,
    );
  }

  MarketIndexQuote _mapIndex(Map<String, dynamic> row) {
    return MarketIndexQuote(
      symbol: ApiParsing.nonEmptyString(row['symbol']),
      name: ApiParsing.nonEmptyString(
        row['name'],
        fallback: ApiParsing.nonEmptyString(row['symbol']),
      ),
      exchangeCode: ApiParsing.nonEmptyString(
        row['exchange_code'],
        fallback: 'NSE',
      ),
      lastValue: ApiParsing.toDouble(row['last_value']),
      changeAmount: ApiParsing.toDouble(row['change']),
      changePercent: ApiParsing.toDouble(row['change_percent']),
      updatedAt: ApiParsing.toDateTime(row['updated_at']),
      isSimulated: false,
    );
  }

  MarketInstrument _mapInstrument(
    Map<String, dynamic> row,
    Map<String, dynamic>? quote,
  ) {
    final type = ApiParsing.nonEmptyString(
      row['instrument_type'],
      fallback: 'EQ',
    ).toUpperCase();
    final category = switch (type) {
      'INDEX' => InstrumentCategory.marketIndex,
      'FUT' => InstrumentCategory.futures,
      'CE' || 'PE' || 'OPT' => InstrumentCategory.options,
      _ => InstrumentCategory.equity,
    };

    final exchangeCode = ApiParsing.nonEmptyString(
      row['exchange_code'],
      fallback: 'NSE',
    );
    final symbol = ApiParsing.nonEmptyString(row['trading_symbol']);
    final underlying = ApiParsing.nonEmptyString(
      row['underlying_symbol'],
      fallback: symbol,
    );
    final name = ApiParsing.nonEmptyString(row['name'], fallback: symbol);
    final hasQuote =
        quote != null &&
        ApiParsing.toNullableDouble(quote['last_price']) != null;

    return MarketInstrument(
      id: ApiParsing.toInt(row['id']),
      tradingSymbol: symbol,
      underlyingSymbol: underlying,
      name: name,
      exchangeCode: exchangeCode,
      supportedExchanges: <String>[exchangeCode],
      category: category,
      instrumentType: type,
      segment: ApiParsing.nonEmptyString(row['segment'], fallback: 'EQUITY'),
      sector: ApiParsing.nonEmptyString(row['segment'], fallback: 'Market'),
      lastPrice: hasQuote ? ApiParsing.toDouble(quote['last_price']) : 0.0,
      openPrice: hasQuote ? ApiParsing.toDouble(quote['open_price']) : 0.0,
      highPrice: hasQuote ? ApiParsing.toDouble(quote['high_price']) : 0.0,
      lowPrice: hasQuote ? ApiParsing.toDouble(quote['low_price']) : 0.0,
      previousClose: hasQuote ? ApiParsing.toDouble(quote['close_price']) : 0.0,
      volume: hasQuote ? ApiParsing.toInt(quote['volume']) : 0,
      lotSize: ApiParsing.toInt(row['lot_size'], fallback: 1),
      tickSize: ApiParsing.toDouble(row['tick_size'], fallback: 0.05),
      expiryDate: ApiParsing.nonEmptyString(row['expiry_date']).isEmpty
          ? null
          : ApiParsing.nonEmptyString(row['expiry_date']),
      strikePrice: ApiParsing.toNullableDouble(row['strike_price']),
      optionType: ApiParsing.nonEmptyString(row['option_type']).isEmpty
          ? null
          : ApiParsing.nonEmptyString(row['option_type']),
      bidPrice: hasQuote
          ? ApiParsing.toNullableDouble(quote['bid_price'])
          : null,
      askPrice: hasQuote
          ? ApiParsing.toNullableDouble(quote['ask_price'])
          : null,
      provider: hasQuote
          ? (ApiParsing.nonEmptyString(quote['provider']).isEmpty
                ? null
                : ApiParsing.nonEmptyString(quote['provider']))
          : null,
      quoteTimestamp: hasQuote
          ? ApiParsing.toDateTime(quote['quote_timestamp'])
          : null,
      quoteStale: hasQuote && quote['stale'] == true,
      hasQuote: hasQuote,
      isSimulated: false,
    );
  }

  OhlcCandle _mapCandle(Map<String, dynamic> row, ChartTimeframe timeframe) {
    final ts = ApiParsing.toDateTime(row['timestamp']) ?? DateTime.now();
    return OhlcCandle(
      timestamp: ts,
      label: _formatLabel(ts, timeframe),
      open: ApiParsing.toDouble(row['open']),
      high: ApiParsing.toDouble(row['high']),
      low: ApiParsing.toDouble(row['low']),
      close: ApiParsing.toDouble(row['close']),
      volume: ApiParsing.toInt(row['volume']),
      source: ApiParsing.nonEmptyString(row['source']).isEmpty
          ? null
          : ApiParsing.nonEmptyString(row['source']),
      isSimulated: false,
    );
  }

  static String _formatLabel(DateTime ts, ChartTimeframe timeframe) {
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
      return '${ts.hour.toString().padLeft(2, '0')}:${ts.minute.toString().padLeft(2, '0')}';
    }
    if (timeframe == ChartTimeframe.oneWeek) {
      return '${ts.day} ${months[ts.month - 1]} ${ts.hour.toString().padLeft(2, '0')}:00';
    }
    return '${ts.day} ${months[ts.month - 1]}';
  }
}
