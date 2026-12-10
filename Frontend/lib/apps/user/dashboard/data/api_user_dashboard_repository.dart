import '../../../../core/network/api_client.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../../shared/api_parsing.dart';
import '../models/user_dashboard_models.dart';
import 'mock_user_dashboard_repository.dart';

/// Production dashboard repository backed by WiseInvestor Django APIs:
/// - `GET portfolio/`
/// - `GET portfolio/holdings/`
/// - `GET portfolio/positions/`
/// - `GET brokers/accounts/` + `GET brokers/accounts/<id>/funds/`
/// - `GET market/indices/`
/// - `GET market/watchlists/` + `GET market/quotes/`
/// - `GET orders/`
class ApiUserDashboardRepository implements UserDashboardRepository {
  ApiUserDashboardRepository({
    required this._apiClient,
    this.organizationId,
    this.organizationIdProvider,
  });

  final ApiClient _apiClient;
  final int? organizationId;
  final int? Function()? organizationIdProvider;
  UserDashboardSnapshot? _lastSnapshot;
  int? _lastSnapshotOrganizationId;

  int? get activeOrganizationId =>
      organizationIdProvider?.call() ?? organizationId;

  Map<String, String>? get _organizationHeaders {
    final orgId = activeOrganizationId;
    return orgId == null
        ? null
        : <String, String>{'X-Organization-ID': '$orgId'};
  }

  @override
  UserDashboardSnapshot? getInitialSnapshot() {
    if (_lastSnapshotOrganizationId != activeOrganizationId) {
      return null;
    }
    return _lastSnapshot;
  }

  @override
  Future<UserDashboardSnapshot> fetchDashboard() async {
    final orgId = activeOrganizationId;
    final headers = _organizationHeaders;
    String? primaryError;
    Map<String, dynamic> portfolioMap = const <String, dynamic>{};
    List<Map<String, dynamic>> holdingsRows = const <Map<String, dynamic>>[];
    List<Map<String, dynamic>> positionRows = const <Map<String, dynamic>>[];
    List<Map<String, dynamic>> indexRows = const <Map<String, dynamic>>[];
    List<Map<String, dynamic>> orderRows = const <Map<String, dynamic>>[];
    List<WatchlistItem> watchlistItems = const <WatchlistItem>[];
    double? availableFunds;

    await Future.wait<void>(<Future<void>>[
      () async {
        try {
          portfolioMap = ApiParsing.asMap(
            await _apiClient.get('portfolio/', headers: headers),
          );
        } catch (error) {
          primaryError = ApiParsing.friendlyError(
            error,
            fallback: 'Unable to load portfolio overview.',
          );
        }
      }(),
      () async {
        try {
          holdingsRows = ApiParsing.extractList(
            await _apiClient.get('portfolio/holdings/', headers: headers),
          );
        } catch (_) {}
      }(),
      () async {
        try {
          positionRows = ApiParsing.extractList(
            await _apiClient.get('portfolio/positions/', headers: headers),
          );
        } catch (_) {}
      }(),
      () async {
        try {
          indexRows = ApiParsing.extractList(
            await _apiClient.get('market/indices/'),
          );
        } catch (_) {}
      }(),
      () async {
        try {
          orderRows = ApiParsing.extractList(await _apiClient.get('orders/'));
        } catch (_) {}
      }(),
      () async {
        watchlistItems = await _fetchWatchlistQuotes();
      }(),
      () async {
        availableFunds = await _fetchTotalAvailableFunds(headers: headers);
      }(),
    ]);

    final connectedBrokers = ApiParsing.toInt(
      portfolioMap['connected_broker_count'],
    );
    final holdingsCount = ApiParsing.toInt(
      portfolioMap['holdings_count'],
      fallback: holdingsRows.length,
    );
    final positionsCount = ApiParsing.toInt(
      portfolioMap['positions_count'],
      fallback: positionRows.length,
    );
    final hasPortfolioData =
        portfolioMap.isNotEmpty &&
        (connectedBrokers > 0 || holdingsCount > 0 || positionsCount > 0);

    final summary = PortfolioSummary(
      totalInvested: ApiParsing.toDouble(portfolioMap['invested_value']),
      currentValue: ApiParsing.toDouble(portfolioMap['current_value']),
      dayChangeAmount: 0.0,
      dayChangePercent: 0.0,
      totalHoldingsCount: holdingsCount,
      hasData: hasPortfolioData,
      hasDayChange: false,
      realizedPnl: ApiParsing.toNullableDouble(portfolioMap['realized_pnl']),
      unrealizedPnl: ApiParsing.toNullableDouble(
        portfolioMap['unrealized_pnl'],
      ),
      totalPnlOverride: ApiParsing.toNullableDouble(portfolioMap['total_pnl']),
      availableFunds: availableFunds,
      connectedBrokerCount: connectedBrokers,
    );

    final allocations = _buildAllocationsFromHoldings(holdingsRows);
    final positions = positionRows
        .map(_mapPosition)
        .where((p) => p.tradingSymbol.isNotEmpty)
        .toList(growable: false);
    final indices = indexRows
        .map(
          (row) => MarketIndexItem(
            symbol: ApiParsing.nonEmptyString(row['symbol']),
            name: ApiParsing.nonEmptyString(
              row['name'],
              fallback: ApiParsing.nonEmptyString(row['symbol']),
            ),
            value: ApiParsing.toDouble(row['last_value']),
            changeAmount: ApiParsing.toDouble(row['change']),
            changePercent: ApiParsing.toDouble(row['change_percent']),
          ),
        )
        .where((item) => item.symbol.isNotEmpty)
        .toList(growable: false);

    final recentActivity = orderRows
        .take(5)
        .map(_mapOrderToActivity)
        .toList(growable: false);

    final snapshot = UserDashboardSnapshot(
      dataNotice: '',
      summary: summary,
      performanceByTimeframe: const <PerformanceTimeframe, PerformanceSeries>{},
      allocations: allocations,
      marketIndices: indices,
      watchlist: watchlistItems,
      recentActivity: recentActivity,
      positions: positions,
      isDemo: false,
      errorMessage: primaryError,
    );
    _lastSnapshotOrganizationId = orgId;
    _lastSnapshot = snapshot;
    return snapshot;
  }

  Future<double?> _fetchTotalAvailableFunds({
    Map<String, String>? headers,
  }) async {
    try {
      final accounts = ApiParsing.extractList(
        await _apiClient.get('brokers/accounts/', headers: headers),
      );
      final connected = accounts
          .where((a) => a['is_connected'] == true)
          .toList(growable: false);
      if (connected.isEmpty) return null;

      var total = 0.0;
      var anyFound = false;
      await Future.wait<void>(
        connected.map((acct) async {
          final id = ApiParsing.nonEmptyString(acct['id']);
          if (id.isEmpty) return;
          try {
            final funds = ApiParsing.asMap(
              await _apiClient.get(
                'brokers/accounts/$id/funds/',
                headers: headers,
              ),
            );
            final avail =
                ApiParsing.toNullableDouble(funds['available_margin']) ??
                ApiParsing.toNullableDouble(funds['available_cash']) ??
                ApiParsing.toNullableDouble(funds['available_balance']);
            if (avail != null) {
              total += avail;
              anyFound = true;
            }
          } catch (_) {}
        }),
      );
      return anyFound ? total : null;
    } catch (_) {
      return null;
    }
  }

  DashboardPositionItem _mapPosition(Map<String, dynamic> row) {
    final netQty = ApiParsing.toInt(row['net_quantity']);
    final avgBuy = ApiParsing.toDouble(row['average_buy_price']);
    final avgSell = ApiParsing.toDouble(row['average_sell_price']);
    return DashboardPositionItem(
      id: ApiParsing.nonEmptyString(row['id']),
      tradingSymbol: ApiParsing.nonEmptyString(row['trading_symbol']),
      exchangeCode: ApiParsing.nonEmptyString(
        row['exchange_code'],
        fallback: 'NSE',
      ),
      productType: ApiParsing.nonEmptyString(
        row['product_type'],
        fallback: 'NRML',
      ),
      netQuantity: netQty,
      averagePrice: netQty >= 0 ? avgBuy : avgSell,
      lastMarketPrice: ApiParsing.toDouble(row['last_market_price']),
      realizedPnl: ApiParsing.toDouble(row['realized_pnl']),
      unrealizedPnl: ApiParsing.toDouble(row['unrealized_pnl']),
      brokerCode: ApiParsing.nonEmptyString(row['broker_code']).isEmpty
          ? null
          : ApiParsing.nonEmptyString(row['broker_code']),
    );
  }

  Future<List<WatchlistItem>> _fetchWatchlistQuotes() async {
    try {
      final watchlists = ApiParsing.extractList(
        await _apiClient.get('market/watchlists/'),
      );
      if (watchlists.isEmpty) return const <WatchlistItem>[];
      final selected = watchlists.firstWhere(
        (wl) => wl['is_default'] == true,
        orElse: () => watchlists.first,
      );
      final items = ApiParsing.extractList(selected['items']);
      if (items.isEmpty) return const <WatchlistItem>[];

      final ids = items
          .map((item) => ApiParsing.toInt(item['instrument']))
          .where((id) => id > 0)
          .take(20)
          .toList(growable: false);

      final quoteById = <int, Map<String, dynamic>>{};
      if (ids.isNotEmpty) {
        try {
          final quotes = ApiParsing.extractList(
            await _apiClient.get(
              'market/quotes/',
              queryParameters: <String, String>{'instruments': ids.join(',')},
            ),
          );
          for (final q in quotes) {
            final id = ApiParsing.toInt(q['instrument_id']);
            if (id > 0) quoteById[id] = q;
          }
        } catch (_) {}
      }

      return items
          .map((item) {
            final instId = ApiParsing.toInt(item['instrument']);
            final quote = quoteById[instId];
            final hasQuote = quote != null;
            final lastPrice = hasQuote
                ? ApiParsing.toDouble(quote['last_price'])
                : 0.0;
            final prevClose = hasQuote
                ? ApiParsing.toDouble(quote['close_price'])
                : 0.0;
            final change = hasQuote && prevClose > 0
                ? lastPrice - prevClose
                : 0.0;
            final pct = hasQuote && prevClose > 0
                ? (change / prevClose) * 100
                : 0.0;
            final symbol = ApiParsing.nonEmptyString(
              item['trading_symbol'],
              fallback: hasQuote
                  ? ApiParsing.nonEmptyString(quote['trading_symbol'])
                  : '',
            );
            final name = ApiParsing.nonEmptyString(
              item['instrument_name'],
              fallback: symbol,
            );
            return WatchlistItem(
              symbol: symbol,
              name: name,
              exchange: ApiParsing.nonEmptyString(
                item['exchange_code'],
                fallback: 'NSE',
              ),
              sector: hasQuote
                  ? ApiParsing.nonEmptyString(
                      quote['provider'],
                      fallback: 'Watchlist',
                    )
                  : 'Watchlist',
              price: lastPrice,
              dayChangeAmount: change,
              dayChangePercent: pct,
              hasQuote: hasQuote,
            );
          })
          .where((item) => item.symbol.isNotEmpty)
          .toList(growable: false);
    } catch (_) {
      return const <WatchlistItem>[];
    }
  }

  List<AssetAllocationItem> _buildAllocationsFromHoldings(
    List<Map<String, dynamic>> holdings,
  ) {
    if (holdings.isEmpty) return const <AssetAllocationItem>[];

    var equityValue = 0.0;
    var equityCount = 0;
    var etfValue = 0.0;
    var etfCount = 0;

    for (final row in holdings) {
      final symbol = ApiParsing.nonEmptyString(row['trading_symbol'])
          .toUpperCase();
      final qty = ApiParsing.toDouble(row['quantity']);
      final currentPrice = ApiParsing.toDouble(row['current_price']);
      final value =
          ApiParsing.toNullableDouble(row['current_value']) ??
          (qty * currentPrice);
      if (value <= 0) continue;

      if (symbol.contains('BEES') || symbol.contains('ETF')) {
        etfValue += value;
        etfCount++;
      } else {
        equityValue += value;
        equityCount++;
      }
    }

    final total = equityValue + etfValue;
    if (total <= 0) return const <AssetAllocationItem>[];

    final list = <AssetAllocationItem>[];
    if (equityValue > 0) {
      list.add(
        AssetAllocationItem(
          id: AssetCategoryId.domesticEquities,
          categoryName: 'Equities',
          percentage: (equityValue / total) * 100,
          amount: equityValue,
          holdingsCount: equityCount,
        ),
      );
    }
    if (etfValue > 0) {
      list.add(
        AssetAllocationItem(
          id: AssetCategoryId.mutualFundsEtfs,
          categoryName: 'ETFs',
          percentage: (etfValue / total) * 100,
          amount: etfValue,
          holdingsCount: etfCount,
        ),
      );
    }
    return list;
  }

  ActivityTransaction _mapOrderToActivity(Map<String, dynamic> row) {
    final side = ApiParsing.nonEmptyString(
      row['transaction_type'],
      fallback: 'BUY',
    ).toUpperCase();
    final symbol = ApiParsing.nonEmptyString(row['trading_symbol']);
    final qty = ApiParsing.toInt(row['quantity']);
    final avgPrice = ApiParsing.toNullableDouble(row['average_price']);
    final orderPrice = ApiParsing.toNullableDouble(row['price']);
    final effectivePrice = (avgPrice != null && avgPrice > 0)
        ? avgPrice
        : (orderPrice ?? 0.0);
    final created =
        ApiParsing.toDateTime(row['submitted_at']) ??
        ApiParsing.toDateTime(row['created_at']);

    return ActivityTransaction(
      id: ApiParsing.nonEmptyString(row['id']),
      type: side == 'SELL' ? ActivityType.sell : ActivityType.buy,
      instrumentName: ApiParsing.nonEmptyString(
        row['instrument_name'],
        fallback: symbol,
      ),
      instrumentSymbol: symbol,
      dateLabel: created == null ? '—' : InrFormatter.formatDate(created),
      amount: qty * effectivePrice,
      quantityLabel: '$qty qty',
      statusLabel: ApiParsing.nonEmptyString(
        row['order_status'] ?? row['status'],
        fallback: 'PENDING',
      ),
    );
  }
}
