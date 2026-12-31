import 'package:flutter/foundation.dart';

import '../../../../core/network/api_client.dart';
import '../../../../core/authentication/auth_session.dart';
import '../../../../core/network/api_exception.dart';
import '../../shared/api_parsing.dart';
import '../models/recommendation_models.dart';
import 'recommendation_repository.dart';

/// Production suggestion repository wired to Intuvane Django APIs:
/// - `GET recommendations/`
/// - `GET recommendations/<id>/`
class ApiRecommendationRepository extends ChangeNotifier
    implements RecommendationRepository {
  ApiRecommendationRepository({
    required this._apiClient,
    this.organizationIdProvider,
    DateTime Function()? clock,
  }) : _clock = clock ?? DateTime.now {
    _lastOrganizationId = organizationId;
    _lastSession = _apiClient.authService.session;
    _lastGeneration = _apiClient.authService.sessionGeneration;
    _apiClient.authService.addListener(_sessionChanged);
  }

  final int? Function()? organizationIdProvider;
  int? get organizationId => organizationIdProvider?.call();
  Object get strategyReadScope =>
      (_apiClient.authService.sessionGeneration, organizationId);
  Map<String, String> get _organizationHeaders => {
    if (organizationId != null) 'X-Organization-ID': organizationId.toString(),
  };

  Future<Map<String, dynamic>> strategyPreferences() async => ApiParsing.asMap(
    await _apiClient.get(
      'recommendations/strategy-preferences/',
      headers: _organizationHeaders,
    ),
  );

  Future<Map<String, dynamic>> saveStrategyPreferences(
    Map<String, dynamic> submission,
  ) async => ApiParsing.asMap(
    await _apiClient.post(
      'recommendations/strategy-preferences/',
      body: submission,
      headers: _organizationHeaders,
    ),
  );

  Future<Map<String, dynamic>> assignedStrategySignals() async =>
      ApiParsing.asMap(
        await _apiClient.get(
          'recommendations/strategy-signals/',
          headers: _organizationHeaders,
        ),
      );

  Future<Map<String, dynamic>> hybridHistory(
    String kind, {
    int page = 1,
    String search = '',
  }) async => ApiParsing.asMap(
    await _apiClient.get(
      'recommendations/hybrid-history/',
      queryParameters: {
        'kind': kind,
        'page': '$page',
        if (search.isNotEmpty) 'search': search,
      },
      headers: _organizationHeaders,
    ),
  );

  Future<List<Map<String, dynamic>>> paperCalls() async =>
      ApiParsing.extractList(
        await _apiClient.get(
          'recommendations/paper/',
          headers: _organizationHeaders,
        ),
      );

  Future<Map<String, dynamic>> v55ExitAlerts() async => ApiParsing.asMap(
    await _apiClient.get(
      'recommendations/paper/',
      queryParameters: {'view': 'exit-alerts'},
      headers: _organizationHeaders,
    ),
  );

  Future<Map<String, dynamic>> v55Ledger(String kind) async => ApiParsing.asMap(
    await _apiClient.get(
      "recommendations/v55-ledger/",
      queryParameters: {"kind": kind},
      headers: _organizationHeaders,
    ),
  );

  Future<Map<String, dynamic>> v55LedgerPage(
    String kind,
    int page,
    String search,
  ) async => ApiParsing.asMap(
    await _apiClient.get(
      'recommendations/v55-ledger/',
      queryParameters: {
        'kind': kind,
        'page': '$page',
        if (search.isNotEmpty) 'search': search,
      },
      headers: _organizationHeaders,
    ),
  );

  Future<Map<String, dynamic>> v55Operations(String? date) async =>
      ApiParsing.asMap(
        await _apiClient.get(
          'recommendations/v55-operations/',
          queryParameters: {if (date != null) 'date': date},
          headers: _organizationHeaders,
        ),
      );

  Future<Map<String, dynamic>> strategyPerformance(
    int wallet,
    String from,
    String to, [
    int page = 1,
  ]) async => ApiParsing.asMap(
    await _apiClient.get(
      'recommendations/strategy-performance/',
      queryParameters: {
        'strategy': 'v55_long',
        'wallet': wallet.toString(),
        'page': page.toString(),
        if (from.isNotEmpty) 'from': from,
        if (to.isNotEmpty) 'to': to,
      },
      headers: _organizationHeaders,
    ),
  );

  Future<Map<String, dynamic>> exportPerformancePdf(
    int wallet,
    String from,
    String to,
    String mode,
  ) async => ApiParsing.asMap(
    await _apiClient.get(
      'recommendations/strategy-performance/',
      queryParameters: {
        'wallet': wallet.toString(),
        'export': 'pdf',
        'mode': mode,
        if (from.isNotEmpty) 'from': from,
        if (to.isNotEmpty) 'to': to,
      },
      headers: _organizationHeaders,
    ),
  );

  Future<void> placePaper(int id, {Object wallet = 100000}) async {
    await _apiClient.post(
      'recommendations/paper/',
      body: {'id': id, 'wallet': wallet},
    );
  }

  final ApiClient _apiClient;
  final DateTime Function() _clock;

  List<WiseRecommendation> _items = const <WiseRecommendation>[];
  bool _isLoading = false;
  bool _hasLoaded = false;
  String? _errorMessage;
  bool _disposed = false;
  late AuthSession _lastSession;
  late int _lastGeneration;
  int? _lastOrganizationId;
  int _scopeEpoch = 0;
  int _pageRequest = 0;

  int get _generation => _apiClient.authService.sessionGeneration;
  bool _current(int epoch, int generation, int? tenant) =>
      !_disposed &&
      epoch == _scopeEpoch &&
      generation == _generation &&
      organizationId == tenant;

  void _clearScopeData() {
    _items = const [];
    _currentPage = 1;
    _totalPages = 1;
    _totalCount = 0;
    _hasLoaded = false;
    _isLoading = false;
    _errorMessage = null;
  }

  void _syncOrganization() {
    if (_lastOrganizationId == organizationId) return;
    _lastOrganizationId = organizationId;
    _scopeEpoch++;
    _clearScopeData();
  }

  void _sessionChanged() {
    if (_disposed || _lastGeneration == _generation) return;
    final sameScope = _apiClient.sameAuthenticatedReadScope(_lastSession);
    _lastSession = _apiClient.authService.session;
    _lastGeneration = _generation;
    _scopeEpoch++;
    if (!sameScope || _lastOrganizationId != organizationId) {
      _lastOrganizationId = organizationId;
      _clearScopeData();
    } else {
      _isLoading = false;
    }
    notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    _scopeEpoch++;
    _clearScopeData();
    _apiClient.authService.removeListener(_sessionChanged);
    super.dispose();
  }

  bool get _scopeCurrent =>
      !_disposed &&
      _lastOrganizationId == organizationId &&
      _lastGeneration == _generation;

  bool get isLoading => _scopeCurrent && _isLoading;
  int _currentPage = 1, _totalPages = 1, _totalCount = 0;
  int get currentPage => _scopeCurrent ? _currentPage : 1;
  int get totalPages => _scopeCurrent ? _totalPages : 1;
  int get totalCount => _scopeCurrent ? _totalCount : 0;
  bool get hasLoaded => _scopeCurrent && _hasLoaded;
  String? get errorMessage => _scopeCurrent ? _errorMessage : null;

  @override
  List<WiseRecommendation> getInitialRecommendations() =>
      _scopeCurrent ? List<WiseRecommendation>.unmodifiable(_items) : const [];

  @override
  Future<List<WiseRecommendation>> fetchRecommendations() =>
      fetchRecommendationsPage(1);

  Future<List<WiseRecommendation>> fetchRecommendationsPage(int page) async {
    if (_disposed) return const [];
    _syncOrganization();
    final epoch = _scopeEpoch;
    final generation = _generation;
    final tenant = organizationId;
    final request = ++_pageRequest;
    bool current() =>
        _current(epoch, generation, tenant) && request == _pageRequest;
    _isLoading = true;
    _errorMessage = null;
    notifyListeners();

    try {
      final raw = await _apiClient.get(
        'recommendations/',
        queryParameters: {'page': '$page'},
        headers: _organizationHeaders,
      );
      if (!current()) return getInitialRecommendations();
      final envelope = ApiParsing.asMap(raw);
      _currentPage = envelope['current_page'] as int? ?? 1;
      _totalPages = envelope['total_pages'] as int? ?? 1;
      _totalCount =
          envelope['count'] as int? ?? ApiParsing.extractList(raw).length;
      final existingById = <int, WiseRecommendation>{
        for (final item in _items) item.id: item,
      };
      _items = ApiParsing.extractList(raw)
          .map((row) {
            final summary = _mapRecommendation(row);
            final prev = existingById[summary.id];
            if (prev != null && summary.legs.isEmpty && prev.legs.isNotEmpty) {
              // List endpoint omits `legs`, `version`, `description`, `entry_start`,
              // `target_value`, `stop_loss_value`, `estimated_capital`.
              // Preserve cached detail attributes while updating summary status.
              return WiseRecommendation(
                id: summary.id,
                recommendationCode: summary.recommendationCode,
                title: summary.title,
                description: summary.description.isNotEmpty
                    ? summary.description
                    : prev.description,
                rationale: summary.rationale.isNotEmpty
                    ? summary.rationale
                    : prev.rationale,
                strategyType: summary.strategyType,
                category: summary.category,
                underlyingSymbol: summary.underlyingSymbol,
                exchangeCode: summary.exchangeCode,
                riskLevel: summary.riskLevel,
                validity: summary.validity,
                status: summary.status,
                publishedAt: summary.publishedAt,
                legs: prev.legs,
                version: prev.version,
                updatedAt: summary.updatedAt ?? prev.updatedAt,
                entryStart: prev.entryStart,
                entryEnd: row.containsKey("entry_end")
                    ? summary.entryEnd
                    : prev.entryEnd,
                expiryDate: row.containsKey("expiry_date")
                    ? summary.expiryDate
                    : prev.expiryDate,
                entryZoneMin: summary.entryZoneMin ?? prev.entryZoneMin,
                entryZoneMax: summary.entryZoneMax ?? prev.entryZoneMax,
                targetValue: summary.targetValue ?? prev.targetValue,
                stopLossValue: summary.stopLossValue ?? prev.stopLossValue,
                estimatedCapital:
                    summary.estimatedCapital ?? prev.estimatedCapital,
                capitalSource: prev.capitalSource,
                capitalUpdatedAt: prev.capitalUpdatedAt,
                riskNotes: summary.riskNotes ?? prev.riskNotes,
                closedAt: summary.closedAt ?? prev.closedAt,
                legCount: summary.legCount ?? prev.legs.length,
                investorDefinedQuantity: summary.investorDefinedQuantity,
                isHistorical: summary.isHistorical,
                isLocked: summary.isLocked,
                isSimulatedDemo: false,
              );
            }
            return summary;
          })
          .toList(growable: false);
      _hasLoaded = true;
    } catch (error) {
      if (!current()) return getInitialRecommendations();
      _errorMessage = ApiParsing.friendlyError(
        error,
        fallback: 'Unable to load researcher recommendations from backend.',
      );
    } finally {
      if (current()) {
        _isLoading = false;
        notifyListeners();
      }
    }
    return getInitialRecommendations();
  }

  @override
  Future<WiseRecommendation?> fetchById(int id) async {
    if (_disposed) return null;
    _syncOrganization();
    final epoch = _scopeEpoch;
    final generation = _generation;
    final tenant = organizationId;
    bool current() => _current(epoch, generation, tenant);
    try {
      final raw = await _apiClient.get(
        'recommendations/$id/',
        headers: _organizationHeaders,
      );
      if (!current()) return null;
      final mapped = _mapRecommendation(ApiParsing.asMap(raw));
      final updated = _items.toList();
      final idx = updated.indexWhere((r) => r.id == id);
      if (idx >= 0) {
        updated[idx] = mapped;
      } else {
        updated.add(mapped);
      }
      _items = updated;
      notifyListeners();
      return mapped;
    } on ApiException catch (error) {
      if (!current()) return null;
      if (error.statusCode == 403) {
        final existing = getById(id);
        if (existing != null) {
          return WiseRecommendation(
            id: existing.id,
            recommendationCode: existing.recommendationCode,
            title: existing.title,
            description: existing.description,
            rationale: error.message,
            strategyType: existing.strategyType,
            category: existing.category,
            underlyingSymbol: existing.underlyingSymbol,
            exchangeCode: existing.exchangeCode,
            riskLevel: existing.riskLevel,
            validity: existing.validity,
            status: existing.status,
            publishedAt: existing.publishedAt,
            legs: existing.legs,
            version: existing.version,
            updatedAt: existing.updatedAt,
            entryStart: existing.entryStart,
            entryEnd: existing.entryEnd,
            expiryDate: existing.expiryDate,
            entryZoneMin: existing.entryZoneMin,
            entryZoneMax: existing.entryZoneMax,
            targetValue: existing.targetValue,
            stopLossValue: existing.stopLossValue,
            estimatedCapital: existing.estimatedCapital,
            capitalSource: existing.capitalSource,
            capitalUpdatedAt: existing.capitalUpdatedAt,
            riskNotes: existing.riskNotes,
            closedAt: existing.closedAt,
            legCount: existing.legCount,
            investorDefinedQuantity: existing.investorDefinedQuantity,
            isHistorical: existing.isHistorical,
            isLocked: true,
            isSimulatedDemo: false,
          );
        }
      }
      rethrow;
    }
  }

  @override
  List<WiseRecommendation> forInstrument(String symbol) {
    if (!_scopeCurrent) return const [];
    return _items
        .where((rec) => rec.matchesInstrument(symbol))
        .toList(growable: false);
  }

  @override
  List<WiseRecommendation> forStrategies() {
    if (!_scopeCurrent) return const [];
    return _items
        .where(
          (rec) =>
              rec.isMultiLegStrategy ||
              rec.category == RecommendationCategory.options,
        )
        .toList(growable: false);
  }

  @override
  WiseRecommendation? getById(int id) {
    if (!_scopeCurrent) return null;
    for (final rec in _items) {
      if (rec.id == id) return rec;
    }
    return null;
  }

  WiseRecommendation _mapRecommendation(Map<String, dynamic> row) {
    final legsRaw = ApiParsing.extractList(row['legs']);
    final legs = legsRaw.map(_mapLeg).toList(growable: false);

    final strategyRaw = ApiParsing.nonEmptyString(row['strategy_type'])
        .toUpperCase();
    final strategyType = switch (strategyRaw) {
      'BEARISH' => RecommendationStrategyType.bearish,
      'NEUTRAL' => RecommendationStrategyType.neutral,
      'CUSTOM' => RecommendationStrategyType.custom,
      _ => RecommendationStrategyType.bullish,
    };

    final categoryRaw = ApiParsing.nonEmptyString(row['category'])
        .toUpperCase();
    final category = switch (categoryRaw) {
      'FUTURES' || 'FUT' => RecommendationCategory.futures,
      'OPTIONS' || 'OPT' => RecommendationCategory.options,
      _ => RecommendationCategory.equity,
    };

    final riskRaw = ApiParsing.nonEmptyString(row['risk_level']).toUpperCase();
    final riskLevel = switch (riskRaw) {
      'LOW' => RecommendationRiskLevel.low,
      'HIGH' => RecommendationRiskLevel.high,
      _ => RecommendationRiskLevel.medium,
    };

    final validityRaw = ApiParsing.nonEmptyString(row['validity'])
        .toUpperCase();
    final validity = switch (validityRaw) {
      'INTRADAY' => RecommendationValidity.intraday,
      'POSITIONAL' => RecommendationValidity.positional,
      _ => RecommendationValidity.swing,
    };

    final statusRaw = ApiParsing.nonEmptyString(row['status']).toUpperCase();
    final status = switch (statusRaw) {
      'PUBLISHED' => RecommendationStatus.published,
      'CLOSED' || 'COMPLETED' => RecommendationStatus.completed,
      'EXPIRED' => RecommendationStatus.expired,
      'CANCELLED' || 'WITHDRAWN' => RecommendationStatus.withdrawn,
      'PAUSED' => RecommendationStatus.paused,
      _ => RecommendationStatus.active,
    };

    final expiry = ApiParsing.nonEmptyString(row['expiry_date']);
    final riskNotes = ApiParsing.nonEmptyString(row['risk_notes']);
    final capitalSource = ApiParsing.nonEmptyString(row['capital_source']);
    final legCount = row['leg_count'] == null
        ? null
        : ApiParsing.toInt(row['leg_count']);

    return WiseRecommendation(
      id: ApiParsing.toInt(row['id']),
      recommendationCode: ApiParsing.nonEmptyString(
        row['recommendation_code'],
        fallback: 'REC-${row['id'] ?? ''}',
      ),
      title: ApiParsing.nonEmptyString(row['title']),
      description: ApiParsing.nonEmptyString(row['description']),
      rationale: ApiParsing.nonEmptyString(row['rationale']),
      strategyType: strategyType,
      category: category,
      underlyingSymbol: ApiParsing.nonEmptyString(row['underlying_symbol']),
      exchangeCode: ApiParsing.nonEmptyString(
        row['exchange_code'],
        fallback: 'NSE',
      ),
      riskLevel: riskLevel,
      validity: validity,
      status: status,
      publishedAt:
          ApiParsing.toDateTime(row['published_at']) ??
          ApiParsing.toDateTime(row['created_at']) ??
          _clock(),
      legs: legs,
      version: ApiParsing.toInt(row['version'], fallback: 1),
      updatedAt: ApiParsing.toDateTime(row['updated_at']),
      entryStart: ApiParsing.toDateTime(row['entry_start']),
      entryEnd: ApiParsing.toDateTime(row['entry_end']),
      expiryDate: expiry.isEmpty ? null : expiry,
      entryZoneMin: ApiParsing.toNullableDouble(row['entry_zone_min']),
      entryZoneMax: ApiParsing.toNullableDouble(row['entry_zone_max']),
      targetValue: ApiParsing.toNullableDouble(row['target_value']),
      stopLossValue: ApiParsing.toNullableDouble(row['stop_loss_value']),
      estimatedCapital: ApiParsing.toNullableDouble(row['estimated_capital']),
      capitalSource: capitalSource.isEmpty ? null : capitalSource,
      capitalUpdatedAt: ApiParsing.toDateTime(row['capital_updated_at']),
      riskNotes: riskNotes.isEmpty ? null : riskNotes,
      closedAt: ApiParsing.toDateTime(row['closed_at']),
      legCount: legCount,
      investorDefinedQuantity: row['investor_defined_quantity'] == true,
      isHistorical:
          row['is_historical'] == true ||
          ApiParsing.nonEmptyString(row['recommendation_type']).toUpperCase() ==
              'HISTORICAL',
      isLocked: row['is_locked'] == true,
      isSimulatedDemo: false,
      hybridExecutionEnabled: row['execution_enabled'] == true,
    );
  }

  RecommendationLegModel _mapLeg(Map<String, dynamic> leg) {
    final symbol = ApiParsing.nonEmptyString(
      leg['trading_symbol'],
      fallback: ApiParsing.nonEmptyString(
        leg['instrument_symbol'],
        fallback: ApiParsing.nonEmptyString(leg['symbol']),
      ),
    );
    final optionType = ApiParsing.nonEmptyString(leg['option_type']);
    final expiry = ApiParsing.nonEmptyString(leg['expiry_date']);
    return RecommendationLegModel(
      legNumber: ApiParsing.toInt(leg['leg_number'], fallback: 1),
      tradingSymbol: symbol,
      instrumentName: ApiParsing.nonEmptyString(
        leg['instrument_name'],
        fallback: symbol,
      ),
      exchangeCode: ApiParsing.nonEmptyString(
        leg['exchange_code'],
        fallback: 'NSE',
      ),
      transactionType: ApiParsing.nonEmptyString(
        leg['transaction_type'],
        fallback: 'BUY',
      ).toUpperCase(),
      productType: ApiParsing.nonEmptyString(
        leg['product_type'],
        fallback: 'CNC',
      ).toUpperCase(),
      quantityType: ApiParsing.nonEmptyString(
        leg['quantity_type'],
        fallback: 'UNITS',
      ).toUpperCase(),
      recommendedQuantity: ApiParsing.toInt(
        leg['recommended_quantity'],
        fallback: 1,
      ),
      lotSize: ApiParsing.toInt(leg['lot_size'], fallback: 1),
      optionType: optionType.isEmpty ? null : optionType.toUpperCase(),
      strikePrice: ApiParsing.toNullableDouble(leg['strike_price']),
      expiryDate: expiry.isEmpty ? null : expiry,
      entryPriceMin: ApiParsing.toNullableDouble(leg['entry_price_min']),
      entryPriceMax: ApiParsing.toNullableDouble(leg['entry_price_max']),
      targetPrice: ApiParsing.toNullableDouble(leg['target_price']),
      stopLossPrice: ApiParsing.toNullableDouble(leg['stop_loss_price']),
      legStatus: ApiParsing.nonEmptyString(
        leg['leg_status'],
        fallback: 'ACTIVE',
      ).toUpperCase(),
      notes: ApiParsing.nonEmptyString(leg['notes']),
    );
  }
}
