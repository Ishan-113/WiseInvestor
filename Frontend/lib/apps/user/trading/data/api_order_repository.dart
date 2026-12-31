import '../../../../core/authentication/auth_session.dart';
import '../../../../core/network/api_client.dart';
import '../../shared/api_parsing.dart';
import '../models/trading_models.dart';
import 'order_repository.dart';

/// Production order & strategy execution repository backed by Django REST APIs:
/// - `GET orders/` (`BrokerOrderSerializer`)
/// - `POST orders/<id>/cancel/`
/// - `GET executions/` (`TradeExecutionSerializer`)
/// - `POST executions/<id>/reconcile/`
/// - `POST recommendations/<id>/execute/`
/// - `GET portfolio/pnl/` (`StrategyPnLSerializer` for actual execution P&L)
class ApiOrderRepository extends OrderRepository {
  ApiOrderRepository({
    required this._apiClient,
    this.organizationId,
    DateTime Function()? clock,
  }) : _clock = clock ?? DateTime.now {
    _lastSessionGeneration = _apiClient.authService.sessionGeneration;
    _lastSession = _apiClient.authService.session;
    _apiClient.authService.addListener(_sessionChanged);
  }

  final ApiClient _apiClient;
  final int? organizationId;
  Map<String, String>? get _headers =>
      organizationId == null ? null : {'X-Organization-ID': '$organizationId'};

  bool _stale(int generation) =>
      _disposed || generation != _apiClient.authService.sessionGeneration;

  void _checkSession(int generation) {
    if (_stale(generation)) {
      throw StateError(
        'Order session changed. Check the order book before retrying.',
      );
    }
  }

  Future<String> previewKiteExits(int id) async {
    final generation = _apiClient.authService.sessionGeneration;
    _checkSession(generation);
    final result = await _apiClient.get(
      'recommendations/$id/',
      headers: _headers,
      queryParameters: {'preview': 'kite-exits'},
    );
    _checkSession(generation);
    return ApiParsing.asMap(result)['preview'] as String;
  }

  Future<Map<String, dynamic>> previewV55Size(int id, String accountId) async {
    final generation = _apiClient.authService.sessionGeneration;
    _checkSession(generation);
    final result = await _apiClient.get(
      'recommendations/$id/',
      headers: _headers,
      queryParameters: {'preview': 'v55-size', 'account_id': accountId},
    );
    _checkSession(generation);
    return ApiParsing.asMap(result);
  }

  final DateTime Function() _clock;

  final List<SimulatedOrderRecord> _orders = <SimulatedOrderRecord>[];
  final List<SimulatedStrategyExecution> _executions =
      <SimulatedStrategyExecution>[];
  final List<SimulatedTradeRecord> _trades = <SimulatedTradeRecord>[];
  bool _isLoading = false;
  bool _hasLoaded = false;
  String? _errorMessage;
  late int _lastSessionGeneration;
  late AuthSession _lastSession;
  int _refreshEpoch = 0;
  int _pendingRefreshes = 0;
  bool _disposed = false;

  void _sessionChanged() {
    final generation = _apiClient.authService.sessionGeneration;
    if (_disposed) return;
    final sameScope = _apiClient.sameAuthenticatedReadScope(_lastSession);
    _lastSession = _apiClient.authService.session;
    if (generation == _lastSessionGeneration) return;
    _lastSessionGeneration = generation;
    _refreshEpoch++;
    _isLoading = false;
    if (!sameScope) {
      _orders.clear();
      _executions.clear();
      _trades.clear();
      _hasLoaded = false;
      _errorMessage = null;
    }
    notifyListeners();
  }

  @override
  void dispose() {
    _orders.clear();
    _executions.clear();
    _trades.clear();
    _disposed = true;
    _refreshEpoch++;
    _apiClient.authService.removeListener(_sessionChanged);
    super.dispose();
  }

  @override
  bool get isSimulatedMode => false;

  @override
  bool get supportsAdHocOrderPlacement => false;

  @override
  bool get supportsActivityLedger => false;

  @override
  bool get isLoading => _isLoading;

  bool get hasLoaded => _hasLoaded;

  @override
  String? get errorMessage => _errorMessage;

  @override
  List<SimulatedOrderRecord> get orders =>
      List<SimulatedOrderRecord>.unmodifiable(_orders);

  @override
  List<SimulatedStrategyExecution> get strategyExecutions =>
      List<SimulatedStrategyExecution>.unmodifiable(_executions);

  @override
  List<SimulatedTradeRecord> get trades =>
      List<SimulatedTradeRecord>.unmodifiable(_trades);

  @override
  List<AccountActivityRecord> get activities => const <AccountActivityRecord>[];

  @override
  void clearError() {
    if (_errorMessage != null) {
      _errorMessage = null;
      notifyListeners();
    }
  }

  @override
  Future<void> refresh() async {
    if (_disposed) return;
    final generation = _apiClient.authService.sessionGeneration;
    final epoch = ++_refreshEpoch;
    final reuseInFlight = _pendingRefreshes++ == 0;
    bool current() =>
        !_disposed &&
        epoch == _refreshEpoch &&
        generation == _apiClient.authService.sessionGeneration;
    _isLoading = true;
    _errorMessage = null;
    notifyListeners();

    try {
      if (!current()) return;
      final results = await Future.wait<dynamic>(<Future<dynamic>>[
        _apiClient.get(
          'orders/',
          headers: _headers,
          reuseInFlight: reuseInFlight,
        ),
        _apiClient.get('executions/', headers: _headers),
        _fetchStrategyPnl(),
      ]);

      if (!current()) return;
      final orderRows = ApiParsing.extractList(results[0]);
      final mappedOrders = <SimulatedOrderRecord>[];
      final ordersByExecutionLegId = <int, SimulatedOrderRecord>{};
      final rawFills = <SimulatedTradeRecord>[];

      for (final row in orderRows) {
        final mapped = _mapOrder(row);
        mappedOrders.add(mapped);
        final execLegId = ApiParsing.toInt(
          row['trade_execution_leg'],
          fallback: -1,
        );
        if (execLegId > 0) {
          ordersByExecutionLegId[execLegId] = mapped;
        }
        final fillsList = ApiParsing.extractList(row['fills']);
        for (final fill in fillsList) {
          final qty = ApiParsing.toInt(fill['fill_quantity']);
          if (qty <= 0) continue;
          rawFills.add(
            SimulatedTradeRecord(
              tradeId: ApiParsing.nonEmptyString(
                fill['broker_trade_id'],
                fallback: 'FILL-${fill['id'] ?? mapped.id}',
              ),
              orderId: mapped.id,
              orderReference: mapped.orderReference,
              tradingSymbol: mapped.tradingSymbol,
              instrumentName: mapped.instrumentName,
              exchangeCode: mapped.exchangeCode,
              side: mapped.side,
              productType: mapped.productType,
              filledQuantity: qty,
              fillPrice: ApiParsing.toDouble(fill['fill_price']),
              charges:
                  ApiParsing.toDouble(fill['brokerage']) +
                  ApiParsing.toDouble(fill['charges']),
              executedAt:
                  ApiParsing.toDateTime(fill['exchange_timestamp']) ??
                  ApiParsing.toDateTime(fill['created_at']) ??
                  mapped.updatedAt,
              strategyExecutionId: mapped.strategyExecutionId,
              isDemo: false,
            ),
          );
        }
      }

      final pnlByExecutionId = results[2] as Map<String, Map<String, dynamic>>;

      final mappedExecutions = ApiParsing.extractList(results[1])
          .map(
            (row) => _mapExecution(
              row,
              ordersByExecutionLegId: ordersByExecutionLegId,
              pnlByExecutionId: pnlByExecutionId,
            ),
          )
          .toList(growable: false);

      _orders
        ..clear()
        ..addAll(mappedOrders);
      _executions
        ..clear()
        ..addAll(mappedExecutions);
      _rebuildTradesFromOrders(rawFills);
      _hasLoaded = true;
    } catch (error) {
      if (current()) {
        _errorMessage = ApiParsing.friendlyError(
          error,
          fallback: 'Unable to load orders and executions from backend.',
        );
      }
    } finally {
      _pendingRefreshes--;
      if (current()) {
        _isLoading = false;
        notifyListeners();
      }
    }
  }

  // Optional P&L enrichment is an independent read, so fetch it in parallel
  // with orders/executions without making its failure fatal.
  Future<Map<String, Map<String, dynamic>>> _fetchStrategyPnl() async {
    final pnlByExecutionId = <String, Map<String, dynamic>>{};
    try {
      final pnlRaw = await _apiClient.get('portfolio/pnl/', headers: _headers);
      final pnlMap = ApiParsing.asMap(pnlRaw);
      for (final s in ApiParsing.extractList(pnlMap['strategies'])) {
        final execId = ApiParsing.nonEmptyString(s['trade_execution']);
        if (execId.isNotEmpty) {
          pnlByExecutionId[execId] = s;
        }
      }
    } catch (_) {
      // P&L enrichment is best-effort; executions remain accurate without it.
    }

    return pnlByExecutionId;
  }

  @override
  Future<SimulatedStrategyExecution> executeRecommendation({
    required int recommendationId,
    required String executionMode,
    String? brokerAccountId,
    String? brokerAccountLabel,
    String? brokerName,
    String? recommendationCode,
    int? recommendationVersion,
    String? strategyName,
    String? underlyingSymbol,
    String? expiryDate,
    int lots = 1,
    String? idempotencyKey,
    int? amoLegNumber,
    String? amoLimitPrice,
    Map<int, String>? limitPrices,
    String? v55SizeTicket,
    bool investorQuantityConfirmed = false,
  }) async {
    final generation = _apiClient.authService.sessionGeneration;
    _checkSession(generation);
    _refreshEpoch++;
    _isLoading = true;
    _errorMessage = null;
    notifyListeners();

    try {
      _checkSession(generation);
      final body = <String, dynamic>{
        'execution_mode': executionMode,
        'lots': lots,
        if (investorQuantityConfirmed) 'investor_quantity_confirmed': true,
        'v55_size_ticket': ?v55SizeTicket,
        'recommendation_version': ?recommendationVersion,
      };
      if (limitPrices != null && limitPrices.isNotEmpty) {
        if (amoLegNumber != null || amoLimitPrice != null) {
          throw ArgumentError(
            'Regular limit and AMO prices cannot be combined.',
          );
        }
        body['leg_overrides'] = [
          for (final entry in limitPrices.entries)
            {
              'leg_number': entry.key,
              'limit_price': entry.value,
              'order_type': 'LIMIT',
            },
        ];
      }
      if ((amoLegNumber == null) != (amoLimitPrice == null)) {
        throw ArgumentError(
          'After Market Orders require a leg and limit price.',
        );
      }
      if (amoLegNumber != null && amoLimitPrice != null) {
        body['order_session'] = 'AMO';
        body['leg_overrides'] = [
          {
            'leg_number': amoLegNumber,
            'limit_price': amoLimitPrice,
            'order_type': 'LIMIT',
          },
        ];
      }
      if (brokerAccountId != null && brokerAccountId.trim().isNotEmpty) {
        body['user_broker_account_id'] =
            int.tryParse(brokerAccountId.trim()) ?? brokerAccountId.trim();
      }
      if (idempotencyKey != null && idempotencyKey.trim().isNotEmpty) {
        body['idempotency_key'] = idempotencyKey.trim();
      }

      final raw = await _apiClient.post(
        'recommendations/$recommendationId/execute/',
        body: body,
        headers: _headers,
        retryStillValid: () => !_disposed,
      );
      final execution = _mapExecution(ApiParsing.asMap(raw));
      _checkSession(generation);
      await refresh();
      _checkSession(generation);
      return execution;
    } catch (error) {
      _checkSession(generation);
      _errorMessage = ApiParsing.friendlyError(
        error,
        fallback: 'Unable to execute recommendation on backend.',
      );
      _isLoading = false;
      notifyListeners();
      rethrow;
    }
  }

  @override
  Future<bool> cancelOrderAsync(String orderId) async {
    final generation = _apiClient.authService.sessionGeneration;
    if (_stale(generation)) return false;
    _refreshEpoch++;
    _isLoading = true;
    _errorMessage = null;
    notifyListeners();

    try {
      if (_stale(generation)) return false;
      await _apiClient.post(
        'orders/$orderId/cancel/',
        headers: _headers,
        retryStillValid: () => !_disposed,
      );
      if (_stale(generation)) return false;
      await refresh();
      if (_stale(generation)) return false;
      return true;
    } catch (error) {
      if (_stale(generation)) return false;
      _errorMessage = ApiParsing.friendlyError(
        error,
        fallback: 'Unable to cancel order on backend.',
      );
      _isLoading = false;
      notifyListeners();
      return false;
    }
  }

  @override
  Future<SimulatedStrategyExecution?> reconcileExecution(
    String executionId,
  ) async {
    final generation = _apiClient.authService.sessionGeneration;
    if (_stale(generation)) return null;
    _refreshEpoch++;
    _isLoading = true;
    _errorMessage = null;
    notifyListeners();

    try {
      if (_stale(generation)) return null;
      final raw = await _apiClient.post(
        'executions/$executionId/reconcile/',
        headers: _headers,
        retryStillValid: () => !_disposed,
      );
      final mapped = _mapExecution(ApiParsing.asMap(raw));
      if (_stale(generation)) return null;
      await refresh();
      if (_stale(generation)) return null;
      return mapped;
    } catch (error) {
      if (_stale(generation)) return null;
      _errorMessage = ApiParsing.friendlyError(
        error,
        fallback: 'Unable to reconcile execution status.',
      );
      _isLoading = false;
      notifyListeners();
      return null;
    }
  }

  @override
  SimulatedOrderRecord submitEquityOrder(
    EquityOrderDraft draft, {
    OrderSimulationOutcome simulation = OrderSimulationOutcome.executed,
  }) {
    throw UnsupportedError(
      'Standalone equity order placement is not available. Only researcher-published recommendations may be executed.',
    );
  }

  @override
  SimulatedStrategyExecution submitStrategyOrder(
    MultiLegStrategyDraft draft, {
    OrderSimulationOutcome simulation = OrderSimulationOutcome.executed,
  }) {
    throw UnsupportedError(
      'Standalone custom strategy placement is not available. Only researcher-published recommendations may be executed.',
    );
  }

  @override
  bool cancelOrder(String orderId) {
    cancelOrderAsync(orderId);
    return true;
  }

  void _rebuildTradesFromOrders(List<SimulatedTradeRecord> rawFills) {
    _trades.clear();
    if (rawFills.isNotEmpty) {
      _trades.addAll(rawFills);
      return;
    }
    _trades.addAll(
      _orders
          .where((order) => order.executedQuantity > 0)
          .map(
            (order) => SimulatedTradeRecord(
              tradeId: 'FILL-${order.id}',
              orderId: order.id,
              orderReference: order.orderReference,
              tradingSymbol: order.tradingSymbol,
              instrumentName: order.instrumentName,
              exchangeCode: order.exchangeCode,
              side: order.side,
              productType: order.productType,
              filledQuantity: order.executedQuantity,
              fillPrice: order.averageExecutionPrice > 0
                  ? order.averageExecutionPrice
                  : (order.orderPrice ?? 0.0),
              charges: order.estimatedCharges.totalCharges,
              executedAt: order.updatedAt,
              strategyExecutionId: order.strategyExecutionId,
              isDemo: false,
            ),
          ),
    );
  }

  SimulatedOrderRecord _mapOrder(Map<String, dynamic> row) {
    final sideCode = ApiParsing.nonEmptyString(
      row['transaction_type'],
      fallback: 'BUY',
    ).toUpperCase();
    final side = sideCode == 'SELL' ? TradeSide.sell : TradeSide.buy;

    final orderTypeCode = ApiParsing.nonEmptyString(
      row['order_type'],
      fallback: 'MARKET',
    ).toUpperCase();
    final orderType = switch (orderTypeCode) {
      'LIMIT' => OrderType.limit,
      'SL' => OrderType.sl,
      'SL-M' || 'SLM' => OrderType.slm,
      _ => OrderType.market,
    };

    final productCode = ApiParsing.nonEmptyString(
      row['product_type'],
      fallback: 'CNC',
    ).toUpperCase();
    final productType = switch (productCode) {
      'MIS' => ProductType.mis,
      'NRML' => ProductType.nrml,
      _ => ProductType.cnc,
    };

    final statusCode = ApiParsing.nonEmptyString(
      row['order_status'] ?? row['status'],
      fallback: 'PENDING',
    ).toUpperCase();
    final status = switch (statusCode) {
      'OPEN' => OrderStatus.open,
      'PARTIAL' || 'PARTIALLY_FILLED' => OrderStatus.partiallyFilled,
      'COMPLETE' ||
      'COMPLETED' ||
      'EXECUTED' ||
      'FILLED' => OrderStatus.executed,
      'REJECTED' || 'FAILED' => OrderStatus.rejected,
      'CANCELLED' => OrderStatus.cancelled,
      _ => OrderStatus.pending,
    };

    final symbol = ApiParsing.nonEmptyString(row['trading_symbol']);
    final now = _clock();
    final execId = ApiParsing.nonEmptyString(row['trade_execution']);
    final brokerAcctId = ApiParsing.nonEmptyString(row['user_broker_account']);
    final submitted =
        ApiParsing.toDateTime(row['submitted_at']) ??
        ApiParsing.toDateTime(row['created_at']) ??
        now;
    final brokerCode = ApiParsing.nonEmptyString(row['broker_code']);
    final alias = ApiParsing.nonEmptyString(row['account_alias']);

    return SimulatedOrderRecord(
      id: ApiParsing.nonEmptyString(row['id']),
      orderReference: ApiParsing.nonEmptyString(
        row['broker_order_id'],
        fallback: 'ORD-${row['id'] ?? ''}',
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
      side: side,
      orderType: orderType,
      productType: productType,
      quantity: ApiParsing.toInt(row['quantity']),
      executedQuantity: ApiParsing.toInt(row['filled_quantity']),
      orderPrice: ApiParsing.toNullableDouble(row['price']),
      triggerPrice: ApiParsing.toNullableDouble(row['trigger_price']),
      averageExecutionPrice: ApiParsing.toDouble(row['average_price']),
      status: status,
      rejectionReason: ApiParsing.nonEmptyString(row['rejection_reason']),
      submittedAt: submitted,
      updatedAt: ApiParsing.toDateTime(row['updated_at']) ?? submitted,
      estimatedCharges: const OrderChargesEstimate(
        brokerage: 0,
        exchangeCharges: 0,
        stt: 0,
        stampDuty: 0,
        sebiCharges: 0,
        gst: 0,
        isEstimate: false,
      ),
      strategyExecutionId: execId.isEmpty ? null : execId,
      legNumber: row['leg_number'] == null
          ? null
          : ApiParsing.toInt(row['leg_number']),
      brokerAccountId: brokerAcctId.isEmpty ? null : brokerAcctId,
      brokerName: brokerCode.isEmpty ? null : brokerCode,
      brokerAccountLabel: alias.isEmpty
          ? (brokerCode.isNotEmpty ? brokerCode : null)
          : alias,
      isDemo: false,
    );
  }

  SimulatedStrategyExecution _mapExecution(
    Map<String, dynamic> row, {
    Map<int, SimulatedOrderRecord> ordersByExecutionLegId =
        const <int, SimulatedOrderRecord>{},
    Map<String, Map<String, dynamic>> pnlByExecutionId =
        const <String, Map<String, dynamic>>{},
  }) {
    final statusCode = ApiParsing.nonEmptyString(
      row['execution_status'] ?? row['status'],
      fallback: 'PENDING',
    ).toUpperCase();
    final status = switch (statusCode) {
      'SUBMITTED' || 'OPEN' => StrategyExecutionStatus.submitted,
      'PARTIAL' ||
      'PARTIALLY_EXECUTED' => StrategyExecutionStatus.partiallyExecuted,
      'COMPLETED' || 'COMPLETE' => StrategyExecutionStatus.completed,
      'FAILED' || 'REJECTED' => StrategyExecutionStatus.failed,
      'CANCELLED' => StrategyExecutionStatus.cancelled,
      _ => StrategyExecutionStatus.pending,
    };

    final snapshot = ApiParsing.asMap(row['recommendation_snapshot']);
    final rawLegs = ApiParsing.extractList(row['legs'] ?? row['orders']);
    final legs = <StrategyOrderLegRecord>[];
    var netCashflow = 0.0;

    for (var i = 0; i < rawLegs.length; i++) {
      final rawLeg = rawLegs[i];
      // Check whether payload is TradeExecutionLegSerializer (has requested_quantity/execution_status)
      // or BrokerOrderSerializer (fallback).
      final isExecutionLeg =
          rawLeg.containsKey('requested_quantity') ||
          rawLeg.containsKey('execution_status');

      if (isExecutionLeg) {
        final legId = ApiParsing.toInt(rawLeg['id'], fallback: -1);
        final linkedOrder = legId > 0 ? ordersByExecutionLegId[legId] : null;
        final sideCode = ApiParsing.nonEmptyString(
          rawLeg['transaction_type'],
          fallback: 'BUY',
        ).toUpperCase();
        final side = sideCode == 'SELL' ? TradeSide.sell : TradeSide.buy;
        final orderTypeCode = ApiParsing.nonEmptyString(
          rawLeg['order_type'],
          fallback: 'MARKET',
        ).toUpperCase();
        final orderType = switch (orderTypeCode) {
          'LIMIT' => OrderType.limit,
          'SL' => OrderType.sl,
          'SL-M' || 'SLM' => OrderType.slm,
          _ => OrderType.market,
        };
        final productCode = ApiParsing.nonEmptyString(
          rawLeg['product_type'],
          fallback: 'CNC',
        ).toUpperCase();
        final productType = switch (productCode) {
          'MIS' => ProductType.mis,
          'NRML' => ProductType.nrml,
          _ => ProductType.cnc,
        };
        final legStatusCode = ApiParsing.nonEmptyString(
          rawLeg['execution_status'] ?? rawLeg['status'],
          fallback: 'PENDING',
        ).toUpperCase();
        final legStatus = switch (legStatusCode) {
          'FILLED' || 'COMPLETE' || 'COMPLETED' => StrategyLegStatus.filled,
          'OPEN' || 'SUBMITTED' => StrategyLegStatus.open,
          'PARTIAL' || 'PARTIALLY_FILLED' => StrategyLegStatus.partiallyFilled,
          'FAILED' || 'REJECTED' => StrategyLegStatus.rejected,
          'CANCELLED' => StrategyLegStatus.cancelled,
          _ => StrategyLegStatus.pending,
        };

        final requestedQty = ApiParsing.toInt(rawLeg['requested_quantity']);
        final filledQty = ApiParsing.toInt(rawLeg['filled_quantity']);
        final avgFill = ApiParsing.toDouble(rawLeg['average_fill_price']);
        final limitPrice = ApiParsing.toNullableDouble(rawLeg['limit_price']);
        final price = avgFill > 0 ? avgFill : (limitPrice ?? 0.0);
        netCashflow += (side == TradeSide.buy ? 1 : -1) * price * requestedQty;

        final legSnapshot = ApiParsing.asMap(rawLeg['leg_snapshot']);
        final symbol = ApiParsing.nonEmptyString(
          rawLeg['trading_symbol'],
          fallback: ApiParsing.nonEmptyString(legSnapshot['trading_symbol']),
        );
        final remarksText = ApiParsing.nonEmptyString(
          rawLeg['remarks'],
          fallback: linkedOrder?.rejectionReason ?? '',
        );

        legs.add(
          StrategyOrderLegRecord(
            legNumber: ApiParsing.toInt(rawLeg['leg_number'], fallback: i + 1),
            tradingSymbol: symbol,
            instrumentName: ApiParsing.nonEmptyString(
              legSnapshot['instrument_name'],
              fallback: symbol,
            ),
            exchangeCode: ApiParsing.nonEmptyString(
              rawLeg['exchange_code'],
              fallback: ApiParsing.nonEmptyString(
                legSnapshot['exchange_code'],
                fallback: 'NSE',
              ),
            ),
            side: side,
            orderType: orderType,
            productType: productType,
            requestedQuantity: requestedQty,
            filledQuantity: filledQty,
            averageFillPrice: avgFill,
            status: legStatus,
            linkedOrderId:
                linkedOrder?.id ?? ApiParsing.nonEmptyString(rawLeg['id']),
            limitPrice: limitPrice,
            remarks: remarksText.isEmpty ? null : remarksText,
          ),
        );
      } else {
        final order = _mapOrder(rawLeg);
        final legStatus = switch (order.status) {
          OrderStatus.executed => StrategyLegStatus.filled,
          OrderStatus.open => StrategyLegStatus.open,
          OrderStatus.partiallyFilled => StrategyLegStatus.partiallyFilled,
          OrderStatus.rejected => StrategyLegStatus.rejected,
          OrderStatus.cancelled => StrategyLegStatus.cancelled,
          OrderStatus.pending => StrategyLegStatus.pending,
        };
        final price = order.averageExecutionPrice > 0
            ? order.averageExecutionPrice
            : (order.orderPrice ?? 0.0);
        netCashflow +=
            (order.side == TradeSide.buy ? 1 : -1) * price * order.quantity;

        legs.add(
          StrategyOrderLegRecord(
            legNumber: order.legNumber ?? (i + 1),
            tradingSymbol: order.tradingSymbol,
            instrumentName: order.instrumentName,
            exchangeCode: order.exchangeCode,
            side: order.side,
            orderType: order.orderType,
            productType: order.productType,
            requestedQuantity: order.quantity,
            filledQuantity: order.executedQuantity,
            averageFillPrice: order.averageExecutionPrice,
            status: legStatus,
            linkedOrderId: order.id,
            limitPrice: order.orderPrice,
            remarks: order.rejectionReason.isEmpty
                ? null
                : order.rejectionReason,
          ),
        );
      }
    }

    final execId = ApiParsing.nonEmptyString(row['id']);
    final pnlRow = pnlByExecutionId[execId];
    final realizedPnl = pnlRow != null
        ? ApiParsing.toNullableDouble(pnlRow['net_realized_pnl'])
        : null;
    final unrealizedPnl = pnlRow != null
        ? ApiParsing.toNullableDouble(pnlRow['unrealized_pnl'])
        : null;
    final charges = pnlRow != null
        ? OrderChargesEstimate(
            brokerage: ApiParsing.toDouble(pnlRow['brokerage']),
            exchangeCharges: ApiParsing.toDouble(pnlRow['exchange_charges']),
            stt: ApiParsing.toDouble(pnlRow['stt']),
            stampDuty: ApiParsing.toDouble(pnlRow['stamp_duty']),
            sebiCharges: 0,
            gst: ApiParsing.toDouble(pnlRow['gst']),
            isEstimate: false,
          )
        : const OrderChargesEstimate(
            brokerage: 0,
            exchangeCharges: 0,
            stt: 0,
            stampDuty: 0,
            sebiCharges: 0,
            gst: 0,
            isEstimate: false,
          );

    final now = _clock();
    final brokerAcctId = ApiParsing.nonEmptyString(row['user_broker_account']);
    final recCode = ApiParsing.nonEmptyString(
      row['recommendation_code'],
      fallback: ApiParsing.nonEmptyString(snapshot['recommendation_code']),
    );
    final recVersion = snapshot['version'] == null
        ? null
        : ApiParsing.toInt(snapshot['version']);
    final remarks = ApiParsing.nonEmptyString(row['remarks']);
    final brokerCode = ApiParsing.nonEmptyString(row['broker_code']);
    final accountAlias = ApiParsing.nonEmptyString(row['account_alias']);

    return SimulatedStrategyExecution(
      id: execId,
      executionCode: ApiParsing.nonEmptyString(
        row['execution_code'],
        fallback: 'EXE-${row['id'] ?? ''}',
      ),
      strategyName: ApiParsing.nonEmptyString(
        row['strategy_name'],
        fallback: ApiParsing.nonEmptyString(
          snapshot['title'],
          fallback: ApiParsing.nonEmptyString(
            row['recommendation_title'],
            fallback: recCode.isNotEmpty
                ? 'Recommendation $recCode'
                : 'Recommendation Execution',
          ),
        ),
      ),
      description: ApiParsing.nonEmptyString(
        row['description'],
        fallback: ApiParsing.nonEmptyString(
          snapshot['description'],
          fallback:
              'Execution mode: ${ApiParsing.nonEmptyString(row['execution_mode'], fallback: 'ASSISTED')}',
        ),
      ),
      underlyingSymbol: ApiParsing.nonEmptyString(
        row['underlying_symbol'],
        fallback: ApiParsing.nonEmptyString(snapshot['underlying_symbol']),
      ),
      expiryDate: ApiParsing.nonEmptyString(
        row['expiry_date'],
        fallback: ApiParsing.nonEmptyString(snapshot['expiry_date']),
      ),
      status: status,
      legs: legs,
      netPremiumAmount: netCashflow.abs(),
      isNetDebit: netCashflow >= 0,
      estimatedCharges: charges,
      initiatedAt:
          ApiParsing.toDateTime(row['initiated_at']) ??
          ApiParsing.toDateTime(row['created_at']) ??
          now,
      completedAt: ApiParsing.toDateTime(row['completed_at']),
      recommendationId: row['recommendation'] == null
          ? null
          : ApiParsing.toInt(row['recommendation']),
      recommendationCode: recCode.isEmpty ? null : recCode,
      recommendationVersion: recVersion,
      totalLots:
          (row['total_lots'] == null ||
              ApiParsing.nonEmptyString(snapshot['category']).toUpperCase() ==
                  'EQUITY')
          ? null
          : ApiParsing.toInt(row['total_lots']),
      brokerAccountId: brokerAcctId.isEmpty ? null : brokerAcctId,
      brokerName: brokerCode.isEmpty ? null : brokerCode,
      brokerAccountLabel: accountAlias.isEmpty
          ? (brokerCode.isNotEmpty ? brokerCode : null)
          : accountAlias,
      actualRealizedPnl: realizedPnl,
      actualUnrealizedPnl: unrealizedPnl,
      remarks: remarks.isEmpty ? null : remarks,
      isDemo: false,
    );
  }
}
