import '../../../../core/network/api_client.dart';
import '../../../../core/network/api_exception.dart';
import '../../shared/api_parsing.dart';
import '../../shared/broker_boundary.dart';
import '../models/broker_portfolio_models.dart';
import 'broker_portfolio_repository.dart';

/// Production portfolio repository backed by Django REST APIs:
/// - `GET portfolio/holdings/?user_broker_account=<id>`
/// - `GET portfolio/positions/?user_broker_account=<id>`
/// - `GET brokers/accounts/<id>/funds/`
/// - `POST portfolio/sync/` (explicit user sync only)
class ApiBrokerPortfolioRepository implements BrokerPortfolioRepository {
  ApiBrokerPortfolioRepository({
    required this._apiClient,
    DateTime Function()? clock,
    this.organizationId,
    this.organizationIdProvider,
  }) : _clock = clock ?? DateTime.now;

  final ApiClient _apiClient;
  final DateTime Function() _clock;
  final int? organizationId;
  final int? Function()? organizationIdProvider;
  final _cache = <String, BrokerAccountPortfolioSnapshot>{};
  final _latest = <String, Object>{};
  int _revision = 0;
  (int?, int, int)? _cacheScope;

  int? get activeOrganizationId => organizationIdProvider == null
      ? organizationId
      : organizationIdProvider!();

  (int?, int, int) get _scope => (
    activeOrganizationId,
    _apiClient.authService.sessionGeneration,
    _revision,
  );

  void invalidateScope() {
    _revision++;
    _latest.clear();
    _cache.clear();
  }

  void _checkScope((int?, int, int) scope, ConnectedBrokerAccount account) {
    if (scope != _scope ||
        (account.organizationId != null &&
            account.organizationId != scope.$1)) {
      throw const ApiException(
        message: 'Portfolio session changed. Reload your accounts.',
        code: 'PORTFOLIO_SCOPE_CHANGED',
      );
    }
  }

  @override
  BrokerAccountPortfolioSnapshot? getSnapshotForAccount(
    ConnectedBrokerAccount account,
  ) {
    if (_cacheScope != _scope) return null;
    final snapshot = _cache[account.id];
    final cached = snapshot?.account;
    if (cached == null ||
        cached.organizationId != account.organizationId ||
        cached.brokerCode != account.brokerCode ||
        cached.brokerClientId != account.brokerClientId ||
        cached.isSimulated != account.isSimulated ||
        cached.credentialVersion != account.credentialVersion ||
        cached.lastAuthenticatedAt != account.lastAuthenticatedAt)
      return null;
    return snapshot;
  }

  Map<String, String>? _headers(int? orgId) =>
      orgId == null ? null : {'X-Organization-ID': '$orgId'};

  Future<BrokerAccountPortfolioSnapshot> syncPortfolioForAccount(
    ConnectedBrokerAccount account,
  ) async {
    final scope = _scope;
    _checkScope(scope, account);
    await _apiClient.post(
      'portfolio/sync/',
      retryStillValid: () => scope == _scope,
      body: {'user_broker_account_id': int.tryParse(account.id) ?? account.id},
      headers: _headers(scope.$1),
    );
    _checkScope(scope, account);
    // No async gap between validation and the public fetch capturing its scope.
    final snapshot = await fetchPortfolioForAccount(account);
    _checkScope(scope, account);
    return snapshot;
  }

  @override
  Future<BrokerAccountPortfolioSnapshot> fetchPortfolioForAccount(
    ConnectedBrokerAccount account,
  ) async {
    final scope = _scope;
    _checkScope(scope, account);
    final operation = Object();
    _latest[account.id] = operation;
    final headers = _headers(scope.$1);
    final accountQuery = <String, String>{'user_broker_account': account.id};
    final holdingsFuture = _apiClient.get(
      'portfolio/holdings/',
      queryParameters: accountQuery,
      headers: headers,
    );
    final positionsFuture = _apiClient.get(
      'portfolio/positions/',
      queryParameters: accountQuery,
      headers: headers,
    );
    final fundsFuture = _fetchFundsSafely(account.id, headers);

    final results = await Future.wait<dynamic>(<Future<dynamic>>[
      holdingsFuture,
      positionsFuture,
      fundsFuture,
    ]);

    final holdings = ApiParsing.extractList(results[0])
        .map((row) => _mapHolding(row, account))
        .toList(growable: false);
    final positions = ApiParsing.extractList(results[1])
        .map((row) => _mapPosition(row, account))
        .toList(growable: false);
    final fundsResult = results[2] as _FundsFetchResult;

    final now = _clock();
    final syncTimes = <DateTime>[
      ...holdings.map((h) => h.lastSyncedAt).whereType<DateTime>(),
      ...positions.map((p) => p.lastSyncedAt).whereType<DateTime>(),
    ];
    final lastSyncedAt = syncTimes.isEmpty
        ? account.lastSyncAt
        : syncTimes.reduce((a, b) => a.isAfter(b) ? a : b);

    final snapshot = BrokerAccountPortfolioSnapshot(
      account: account,
      holdings: holdings,
      positions: positions,
      funds:
          fundsResult.funds ??
          BrokerFundsSummary(
            brokerAccountId: account.id,
            brokerCode: account.brokerCode,
            brokerName: account.brokerName,
            accountLabel: account.displayLabel,
            availableBalance: 0.0,
            usedMargin: 0.0,
            availableMargin: 0.0,
            collateral: 0.0,
            lastSyncedAt: now,
            hasData: false,
            isSimulated: false,
          ),
      lastSyncedAt: lastSyncedAt,
      isSimulated: false,
      errorMessage: fundsResult.errorMessage,
    );

    _checkScope(scope, account);
    if (_latest[account.id] != operation) {
      throw const ApiException(
        message: 'A newer portfolio request started.',
        code: 'PORTFOLIO_SUPERSEDED',
      );
    }
    if (_cacheScope != scope) _cache.clear();
    _cacheScope = scope;
    _cache[account.id] = snapshot;
    return snapshot;
  }

  Future<_FundsFetchResult> _fetchFundsSafely(
    String accountId,
    Map<String, String>? headers,
  ) async {
    try {
      final raw = await _apiClient.get(
        'brokers/accounts/$accountId/funds/',
        headers: headers,
      );
      final map = ApiParsing.asMap(raw);
      final availableCash = ApiParsing.toDouble(map['available_cash']);
      final utilizedMargin = ApiParsing.toDouble(map['utilized_margin']);
      final collateral = ApiParsing.toDouble(map['collateral']);
      final totalBalance = ApiParsing.toNullableDouble(map['total_balance']);
      return _FundsFetchResult(
        funds: BrokerFundsSummary(
          brokerAccountId: accountId,
          brokerCode: ApiParsing.nonEmptyString(map['broker_code']),
          brokerName: ApiParsing.nonEmptyString(
            map['broker_code'],
            fallback: 'Broker',
          ),
          accountLabel: ApiParsing.nonEmptyString(
            map['account_id'],
            fallback: accountId,
          ),
          availableBalance: totalBalance ?? availableCash,
          usedMargin: utilizedMargin,
          availableMargin: availableCash,
          collateral: collateral,
          lastSyncedAt: _clock(),
          currency: ApiParsing.nonEmptyString(map['currency'], fallback: 'INR'),
          supportsWithdrawableCashDistinction: false,
          hasData: true,
          isSimulated: false,
        ),
      );
    } on ApiException catch (error) {
      return _FundsFetchResult(errorMessage: error.message);
    } catch (error) {
      return _FundsFetchResult(
        errorMessage: ApiParsing.friendlyError(
          error,
          fallback: 'Funds data temporarily unavailable.',
        ),
      );
    }
  }

  BrokerHoldingItem _mapHolding(
    Map<String, dynamic> row,
    ConnectedBrokerAccount account,
  ) {
    final symbol = ApiParsing.nonEmptyString(row['trading_symbol']);
    return BrokerHoldingItem(
      id: ApiParsing.nonEmptyString(row['id']),
      brokerAccountId: ApiParsing.nonEmptyString(
        row['user_broker_account'],
        fallback: account.id,
      ),
      brokerCode: ApiParsing.nonEmptyString(
        row['broker_code'],
        fallback: account.brokerCode,
      ),
      tradingSymbol: symbol,
      instrumentName: ApiParsing.nonEmptyString(
        row['instrument_name'],
        fallback: symbol,
      ),
      exchangeCode: ApiParsing.nonEmptyString(
        row['exchange_code'],
        fallback: 'NSE',
      ),
      quantity: ApiParsing.toInt(row['quantity']),
      averagePrice: ApiParsing.toDouble(row['average_price']),
      currentPrice: ApiParsing.toDouble(row['current_price']),
      lastSyncedAt: ApiParsing.toDateTime(row['last_synced_at']),
      isSimulated: false,
    );
  }

  BrokerPositionItem _mapPosition(
    Map<String, dynamic> row,
    ConnectedBrokerAccount account,
  ) {
    final symbol = ApiParsing.nonEmptyString(row['trading_symbol']);
    final netQty = ApiParsing.toInt(row['net_quantity']);
    final productCode = ApiParsing.nonEmptyString(
      row['product_type'],
      fallback: 'CNC',
    ).toUpperCase();
    final productType = switch (productCode) {
      'MIS' => PositionProductType.intraday,
      'NRML' => PositionProductType.carryForward,
      _ => PositionProductType.delivery,
    };

    return BrokerPositionItem(
      id: ApiParsing.nonEmptyString(row['id']),
      brokerAccountId: ApiParsing.nonEmptyString(
        row['user_broker_account'],
        fallback: account.id,
      ),
      brokerCode: ApiParsing.nonEmptyString(
        row['broker_code'],
        fallback: account.brokerCode,
      ),
      tradingSymbol: symbol,
      instrumentName: ApiParsing.nonEmptyString(
        row['instrument_name'],
        fallback: symbol,
      ),
      exchangeCode: ApiParsing.nonEmptyString(
        row['exchange_code'],
        fallback: 'NSE',
      ),
      productType: productType,
      buyQuantity: netQty > 0 ? netQty : 0,
      sellQuantity: netQty < 0 ? -netQty : 0,
      averageBuyPrice: ApiParsing.toDouble(row['average_buy_price']),
      averageSellPrice: ApiParsing.toDouble(row['average_sell_price']),
      lastTradedPrice: ApiParsing.toDouble(row['last_market_price']),
      realizedPnl: ApiParsing.toDouble(row['realized_pnl']),
      unrealizedPnlOverride: ApiParsing.toNullableDouble(row['unrealized_pnl']),
      lastSyncedAt: ApiParsing.toDateTime(row['last_synced_at']),
      isSimulated: false,
    );
  }
}

class _FundsFetchResult {
  const _FundsFetchResult({this.funds, this.errorMessage});

  final BrokerFundsSummary? funds;
  final String? errorMessage;
}
