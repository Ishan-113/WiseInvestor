import 'package:flutter/foundation.dart';

import '../../../../core/network/api_client.dart';
import '../../shared/api_parsing.dart';
import '../models/market_models.dart';
import 'market_repository.dart';

/// Production market-data repository wired to WiseInvestor Django endpoints:
/// - `GET instruments/`
/// - `GET market/candles/?instrument_id=&timeframe=&limit=`
class ApiMarketRepository extends ChangeNotifier implements MarketRepository {
  ApiMarketRepository({required this._apiClient});

  final ApiClient _apiClient;

  List<MarketInstrument> _instruments = const <MarketInstrument>[];
  final Map<String, InstrumentChartData> _chartCache =
      <String, InstrumentChartData>{};
  bool _isLoading = false;
  bool _hasLoaded = false;
  String? _errorMessage;

  bool get isLoading => _isLoading;
  bool get hasLoaded => _hasLoaded;
  String? get errorMessage => _errorMessage;

  @override
  MarketOverviewData getInitialOverview() => _buildOverview();

  @override
  Future<MarketOverviewData> fetchOverview() async {
    _isLoading = true;
    _errorMessage = null;
    notifyListeners();

    try {
      final rawInstruments = ApiParsing.extractList(
        await _apiClient.get(
          'instruments/',
          queryParameters: const {'catalog': '1'},
        ),
      );
      _instruments = rawInstruments
          .map(_mapInstrument)
          .where((i) => i.tradingSymbol.isNotEmpty)
          .toList(growable: false);
      _hasLoaded = true;
    } catch (error) {
      _instruments = const [];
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
    final mapped = rows
        .map(_mapInstrument)
        .where((i) => i.tradingSymbol.isNotEmpty)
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
    return MarketOverviewData(
      status: MarketSessionStatus.unavailable,
      statusNote: _errorMessage ?? 'Instrument catalog',
      indices: const [],
      instruments: List<MarketInstrument>.unmodifiable(_instruments),
      topGainers: const [],
      topLosers: const [],
      mostActive: const [],
      errorMessage: _errorMessage,
      isSimulated: false,
    );
  }

  MarketInstrument _mapInstrument(Map<String, dynamic> row) {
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
    final name = ApiParsing.nonEmptyString(
      row['company_name'],
      fallback: ApiParsing.nonEmptyString(row['name'], fallback: symbol),
    );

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
      lastPrice: 0,
      openPrice: 0,
      highPrice: 0,
      lowPrice: 0,
      previousClose: 0,
      volume: 0,
      lotSize: ApiParsing.toInt(row['lot_size'], fallback: 1),
      tickSize: ApiParsing.toDouble(row['tick_size'], fallback: 0.05),
      expiryDate: ApiParsing.nonEmptyString(row['expiry_date']).isEmpty
          ? null
          : ApiParsing.nonEmptyString(row['expiry_date']),
      strikePrice: ApiParsing.toNullableDouble(row['strike_price']),
      optionType: ApiParsing.nonEmptyString(row['option_type']).isEmpty
          ? null
          : ApiParsing.nonEmptyString(row['option_type']),
      hasQuote: false,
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
