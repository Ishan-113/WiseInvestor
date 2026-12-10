import '../../shared/broker_boundary.dart';

/// Development-only mock repository managing simulated broker connections.
///
/// Clearly labels every connection as simulated (`isSimulated = true`), stores
/// no real API keys or broker secrets, and allows the User App to start with
/// zero connected accounts so broker linking remains optional.
class MockBrokerRepository extends BrokerConnectionRepository {
  MockBrokerRepository({
    List<ConnectedBrokerAccount> initialAccounts =
        const <ConnectedBrokerAccount>[],
    this.simulatedDelay = Duration.zero,
    this.simulateConnectError = false,
    DateTime Function()? clock,
  }) : _clock = clock ?? DateTime.now {
    _accounts.addAll(initialAccounts);
  }

  final Duration simulatedDelay;
  bool simulateConnectError;
  final DateTime Function() _clock;

  final List<ConnectedBrokerAccount> _accounts = <ConnectedBrokerAccount>[];
  final List<BrokerConnectionEvent> _events = <BrokerConnectionEvent>[];
  bool _isLoading = false;
  String? _errorMessage;
  int _sequence = 100;
  int _eventSequence = 0;

  static const int _maxAccounts = 3;

  static const List<BrokerProviderInfo> _brokers = <BrokerProviderInfo>[
    BrokerProviderInfo(
      brokerCode: 'ZERODHA',
      brokerName: 'Zerodha',
      tagline: 'Kite Connect (Equity, F&O, Mutual Funds via Backend OAuth)',
      isEnabledForDemo: true,
      isActive: true,
      isBackendAdapterReady: true,
      supportsOrders: true,
      supportsQuotes: true,
      supportsEquity: true,
      supportsDerivatives: true,
      availabilityNote: 'Simulated connection available',
      isSimulated: true,
    ),
    BrokerProviderInfo(
      brokerCode: 'UPSTOX',
      brokerName: 'Upstox',
      tagline: 'Multi-broker architecture slot (Backend adapter planned)',
      isEnabledForDemo: false,
      supportsOrders: true,
      supportsQuotes: true,
      supportsEquity: true,
      supportsDerivatives: true,
      availabilityNote: 'Planned Backend Adapter',
      isSimulated: true,
    ),
    BrokerProviderInfo(
      brokerCode: 'ANGEL_ONE',
      brokerName: 'Angel One',
      tagline: 'SmartAPI slot (Backend adapter planned)',
      isEnabledForDemo: false,
      supportsOrders: true,
      supportsQuotes: true,
      supportsEquity: true,
      supportsDerivatives: true,
      availabilityNote: 'Planned Backend Adapter',
      isSimulated: true,
    ),
  ];

  @override
  bool get isSimulatedMode => true;

  @override
  List<BrokerProviderInfo> get availableBrokers =>
      List<BrokerProviderInfo>.unmodifiable(_brokers);

  @override
  List<ConnectedBrokerAccount> get accounts =>
      List<ConnectedBrokerAccount>.unmodifiable(_accounts);

  @override
  List<ConnectedBrokerAccount> get usableAccounts =>
      List<ConnectedBrokerAccount>.unmodifiable(
        _accounts.where((a) => a.isUsableForOrders),
      );

  @override
  bool get isLoading => _isLoading;

  @override
  BrokerAccountLimits? get accountLimits {
    final used = _accounts
        .where((account) => account.status != BrokerAccountStatus.disconnected)
        .length;
    return BrokerAccountLimits(
      maxAccounts: _maxAccounts,
      usedAccounts: used,
      remainingAccounts: (_maxAccounts - used) < 0 ? 0 : _maxAccounts - used,
      canConnect: used < _maxAccounts,
      source: 'DEFAULT',
    );
  }

  @override
  String? get errorMessage => _errorMessage;

  String nextSuggestedClientId(String brokerCode) {
    final prefix = brokerCode.toUpperCase() == 'ZERODHA'
        ? 'ZD-DEMO'
        : '${brokerCode.toUpperCase()}-DEMO';
    var suffix = _accounts.length + 101;
    while (_accounts.any(
      (a) =>
          a.brokerCode == brokerCode &&
          a.brokerClientId.toUpperCase() == '$prefix-$suffix',
    )) {
      suffix++;
    }
    return '$prefix-$suffix';
  }

  String nextSuggestedAlias() {
    final index = _accounts.length + 1;
    return index == 1 ? 'Personal Trading' : 'Trading Account #$index';
  }

  @override
  void clearError() {
    if (_errorMessage != null) {
      _errorMessage = null;
      notifyListeners();
    }
  }

  @override
  Future<void> refresh() async {
    _isLoading = true;
    _errorMessage = null;
    notifyListeners();
    if (simulatedDelay > Duration.zero) {
      await Future<void>.delayed(simulatedDelay);
    }
    _isLoading = false;
    notifyListeners();
  }

  @override
  Future<ConnectedBrokerAccount> connectAccount({
    required String brokerCode,
    required String accountAlias,
    required String brokerClientId,
  }) async {
    _isLoading = true;
    _errorMessage = null;
    notifyListeners();

    try {
      if (simulatedDelay > Duration.zero) {
        await Future<void>.delayed(simulatedDelay);
      }
      if (simulateConnectError) {
        throw StateError(
          'Simulated broker connection error. Retry or check Backend availability.',
        );
      }

      final provider = _brokers.firstWhere(
        (b) => b.brokerCode == brokerCode,
        orElse: () => throw ArgumentError('Unsupported broker: $brokerCode'),
      );
      if (!provider.isEnabledForDemo) {
        throw StateError(
          '${provider.brokerName} adapter is planned for a future Backend phase.',
        );
      }

      final cleanAlias = accountAlias.trim();
      final cleanClientId = brokerClientId.trim().toUpperCase();
      if (cleanAlias.isEmpty) {
        throw ArgumentError('Account alias is required.');
      }
      if (cleanClientId.isEmpty) {
        throw ArgumentError('Client ID is required.');
      }

      final duplicate = _accounts.any(
        (a) =>
            a.brokerCode == brokerCode &&
            a.brokerClientId.toUpperCase() == cleanClientId,
      );
      if (duplicate) {
        throw StateError(
          '${provider.brokerName} account $cleanClientId is already connected.',
        );
      }

      final now = _clock();
      _sequence++;
      final created = ConnectedBrokerAccount(
        id: 'BRK-DEMO-$_sequence',
        brokerCode: provider.brokerCode,
        brokerName: provider.brokerName,
        brokerClientId: cleanClientId,
        accountAlias: cleanAlias,
        status: BrokerAccountStatus.connected,
        lastAuthenticatedAt: now,
        lastSyncAt: now,
        tokenExpiry: now.add(const Duration(hours: 12)),
        availableDemoMargin: 500000.00 + (_accounts.length * 150000.00),
        isSimulated: true,
        isPrimary: _accounts.isEmpty,
        syncEnabled: true,
        lastSyncStatus: BrokerSyncStatus.ok,
      );

      _accounts.add(created);
      _logEvent(
        accountId: created.id,
        eventType: 'ACCOUNT_CONNECTED',
        label: 'Simulated account connected',
        detail: <String, dynamic>{
          'broker_code': created.brokerCode,
          'account_alias': created.accountAlias,
        },
      );
      _isLoading = false;
      notifyListeners();
      return created;
    } catch (error) {
      _isLoading = false;
      _errorMessage = error is ArgumentError
          ? '${error.message}'
          : error.toString().replaceFirst('Bad state: ', '');
      notifyListeners();
      rethrow;
    }
  }

  @override
  Future<ConnectedBrokerAccount> reconnectAccount(String accountId) async {
    _isLoading = true;
    _errorMessage = null;
    notifyListeners();

    try {
      if (simulatedDelay > Duration.zero) {
        await Future<void>.delayed(simulatedDelay);
      }
      if (simulateConnectError) {
        throw StateError('Simulated reconnect failure. Please try again.');
      }
      final idx = _accounts.indexWhere((a) => a.id == accountId);
      if (idx < 0) {
        throw StateError('Broker account not found.');
      }
      final now = _clock();
      final updated = _accounts[idx].copyWith(
        status: BrokerAccountStatus.connected,
        lastAuthenticatedAt: now,
        lastSyncAt: now,
        tokenExpiry: now.add(const Duration(hours: 12)),
        lastSyncStatus: BrokerSyncStatus.ok,
        clearLastSyncError: true,
        clearLastError: true,
      );
      _accounts[idx] = updated;
      _logEvent(
        accountId: updated.id,
        eventType: 'ACCOUNT_RECONNECTED',
        label: 'Simulated account reconnected',
        detail: <String, dynamic>{'broker_code': updated.brokerCode},
      );
      _isLoading = false;
      notifyListeners();
      return updated;
    } catch (error) {
      _isLoading = false;
      _errorMessage = error.toString().replaceFirst('Bad state: ', '');
      notifyListeners();
      rethrow;
    }
  }

  @override
  Future<void> disconnectAccount(String accountId) async {
    _isLoading = true;
    _errorMessage = null;
    notifyListeners();

    if (simulatedDelay > Duration.zero) {
      await Future<void>.delayed(simulatedDelay);
    }

    _accounts.removeWhere((a) => a.id == accountId);
    _logEvent(
      accountId: accountId,
      eventType: 'ACCOUNT_DISCONNECTED',
      label: 'Simulated account disconnected',
      detail: const <String, dynamic>{},
    );
    _isLoading = false;
    notifyListeners();
  }

  @override
  Future<BrokerSyncResult> syncAccount(String accountId) async {
    _isLoading = true;
    _errorMessage = null;
    notifyListeners();

    try {
      if (simulatedDelay > Duration.zero) {
        await Future<void>.delayed(simulatedDelay);
      }
      final idx = _accounts.indexWhere((account) => account.id == accountId);
      if (idx < 0) {
        throw StateError('Broker account not found.');
      }
      final account = _accounts[idx];
      if (!account.canSync) {
        throw StateError('Broker session is not active. Reconnect first.');
      }
      final now = _clock();
      _accounts[idx] = account.copyWith(
        lastSyncAt: now,
        lastSyncStatus: BrokerSyncStatus.ok,
        clearLastSyncError: true,
      );
      _logEvent(
        accountId: accountId,
        eventType: 'ACCOUNT_SYNCED',
        label: 'Simulated portfolio sync completed',
        detail: <String, dynamic>{
          'holdings_count': 2,
          'positions_count': 0,
        },
      );
      return BrokerSyncResult(
        accountId: accountId,
        brokerCode: account.brokerCode,
        brokerName: account.brokerName,
        clientId: account.brokerClientId,
        profileName: account.accountAlias,
        availableCash: account.marginIfKnown,
        utilizedMargin: 0,
        totalBalance: account.marginIfKnown,
        holdingsCount: 2,
        positionsCount: 0,
        syncedAt: now,
      );
    } catch (error) {
      _errorMessage = error.toString().replaceFirst('Bad state: ', '');
      rethrow;
    } finally {
      _isLoading = false;
      notifyListeners();
    }
  }

  @override
  Future<ConnectedBrokerAccount> updateAccountSettings(
    String accountId, {
    String? accountAlias,
    bool? syncEnabled,
    bool? isPrimary,
  }) async {
    _isLoading = true;
    _errorMessage = null;
    notifyListeners();

    try {
      final idx = _accounts.indexWhere((account) => account.id == accountId);
      if (idx < 0) {
        throw StateError('Broker account not found.');
      }
      final updated = _accounts[idx].copyWith(
        accountAlias: accountAlias?.trim(),
        syncEnabled: syncEnabled,
        isPrimary: isPrimary,
      );
      _accounts[idx] = updated;
      if (isPrimary == true) {
        for (var index = 0; index < _accounts.length; index++) {
          if (_accounts[index].id != updated.id && _accounts[index].isPrimary) {
            _accounts[index] = _accounts[index].copyWith(isPrimary: false);
          }
        }
      }
      _logEvent(
        accountId: accountId,
        eventType: 'SETTINGS_UPDATED',
        label: 'Simulated account settings updated',
        detail: <String, dynamic>{
          if (accountAlias != null) 'account_alias': updated.accountAlias,
          'sync_enabled': ?syncEnabled,
          'is_primary': ?isPrimary,
        },
      );
      return updated;
    } catch (error) {
      _errorMessage = error.toString().replaceFirst('Bad state: ', '');
      rethrow;
    } finally {
      _isLoading = false;
      notifyListeners();
    }
  }

  @override
  Future<List<BrokerConnectionEvent>> fetchAccountEvents(String accountId) async {
    if (simulatedDelay > Duration.zero) {
      await Future<void>.delayed(simulatedDelay);
    }
    return _events
        .where((event) => event.detail['account_id'] == accountId)
        .toList(growable: false)
        .reversed
        .toList(growable: false);
  }

  void _logEvent({
    required String accountId,
    required String eventType,
    required String label,
    required Map<String, dynamic> detail,
  }) {
    _eventSequence++;
    _events.add(
      BrokerConnectionEvent(
        id: 'EVT-SIM-$_eventSequence',
        eventType: eventType,
        eventTypeLabel: label,
        detail: <String, dynamic>{'account_id': accountId, ...detail},
        createdAt: _clock(),
      ),
    );
  }

  /// Marks an existing account as needing reconnection to support testing and
  /// demonstration of Backend token expiry states.
  void markReconnectRequired(String accountId) {
    final idx = _accounts.indexWhere((a) => a.id == accountId);
    if (idx < 0) return;
    _accounts[idx] = _accounts[idx].copyWith(
      status: BrokerAccountStatus.reconnectRequired,
      tokenExpiry: _clock().subtract(const Duration(minutes: 5)),
    );
    notifyListeners();
  }
}
