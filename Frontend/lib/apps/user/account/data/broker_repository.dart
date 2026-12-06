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
  bool _isLoading = false;
  String? _errorMessage;
  int _sequence = 100;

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
      );

      _accounts.add(created);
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
      );
      _accounts[idx] = updated;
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
    _isLoading = false;
    notifyListeners();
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
