import 'package:flutter/foundation.dart';

/// Broker-independent execution & account adapter boundary for the User App.
///
/// Design rules:
/// - UI and trading repositories depend only on these canonical abstractions,
///   never on Zerodha-specific SDK types or secrets.
/// - Broker authentication, API keys, secrets, and access tokens stay strictly
///   on the Django Backend (`apps/brokers` and `integrations/brokers`).
/// - Backend endpoints used by real repository wiring:
///   - `GET brokers/?include_inactive=true`
///   - `POST brokers/connect/`
///   - `GET brokers/callback/`
///   - `GET brokers/accounts/`
///   - `DELETE brokers/accounts/<account_id>/`
///   - `GET brokers/accounts/<account_id>/funds/`
enum BrokerConnectionState {
  simulatedDemo('Simulated Trading', 'Local simulation — no broker connected'),
  disconnected('Not Connected', 'Connect a supported broker via Backend'),
  connected('Connected', 'Authenticated via WiseInvestor Backend');

  const BrokerConnectionState(this.label, this.description);

  final String label;
  final String description;
}

/// Lifecycle status of a user's linked broker account, aligned with Backend
/// `UserBrokerAccount.is_connected` and `is_token_expired`.
enum BrokerAccountStatus {
  connected('Connected', 'Authenticated broker session ready'),
  reconnectRequired(
    'Reconnect Required',
    'Broker session expired — reconnect before syncing or executing orders',
  ),
  disconnected('Disconnected', 'Account disconnected');

  const BrokerAccountStatus(this.label, this.description);

  final String label;
  final String description;

  bool get isUsableForOrders => this == BrokerAccountStatus.connected;

  String labelFor({required bool isSimulated}) {
    if (!isSimulated) return label;
    return switch (this) {
      BrokerAccountStatus.connected => 'Connected (Simulated)',
      BrokerAccountStatus.reconnectRequired =>
        'Reconnect Required (Simulated)',
      BrokerAccountStatus.disconnected => 'Disconnected',
    };
  }

  String descriptionFor({required bool isSimulated}) {
    if (!isSimulated) return description;
    return switch (this) {
      BrokerAccountStatus.connected =>
        'Active simulated session ready for review',
      BrokerAccountStatus.reconnectRequired =>
        'Simulated session expired — reconnect before placing orders',
      BrokerAccountStatus.disconnected => 'Account disconnected',
    };
  }
}

/// Supported broker provider catalog model aligned with Backend `BrokerSerializer`.
@immutable
class BrokerProviderInfo {
  const BrokerProviderInfo({
    required this.brokerCode,
    required this.brokerName,
    required this.tagline,
    this.isEnabledForDemo = false,
    this.isActive = false,
    this.isBackendAdapterReady = false,
    this.supportsOrders = true,
    this.supportsQuotes = true,
    this.supportsWebsocket = false,
    this.supportsEquity = true,
    this.supportsDerivatives = true,
    this.organizationCode,
    this.availabilityNote = 'Backend Adapter Status Unknown',
    this.isSimulated = false,
  });

  final String brokerCode;
  final String brokerName;
  final String tagline;
  final bool isEnabledForDemo;
  final bool isActive;
  final bool isBackendAdapterReady;
  final bool supportsOrders;
  final bool supportsQuotes;
  final bool supportsWebsocket;
  final bool supportsEquity;
  final bool supportsDerivatives;
  final String? organizationCode;
  final String availabilityNote;
  final bool isSimulated;

  bool get isAvailableForConnection =>
      isSimulated ? isEnabledForDemo : isActive;
}

/// Backend authorization initiation payload returned by `POST brokers/connect/`.
@immutable
class BrokerAuthInitiation {
  const BrokerAuthInitiation({
    required this.brokerCode,
    required this.brokerName,
    required this.state,
    required this.authorizationUrl,
  });

  final String brokerCode;
  final String brokerName;
  final String state;
  final String authorizationUrl;
}

/// Connected user broker account model aligned with Backend
/// `UserBrokerAccountSerializer`, supporting multiple brokers and multiple
/// accounts per user.
@immutable
class ConnectedBrokerAccount {
  const ConnectedBrokerAccount({
    required this.id,
    required this.brokerCode,
    required this.brokerName,
    required this.brokerClientId,
    required this.accountAlias,
    required this.status,
    required this.lastAuthenticatedAt,
    required this.lastSyncAt,
    this.tokenExpiry,
    this.availableMargin,
    this.availableDemoMargin = 0.0,
    this.supportsOrders = true,
    this.isSimulated = false,
  });

  final String id;
  final String brokerCode;
  final String brokerName;
  final String brokerClientId;
  final String accountAlias;
  final BrokerAccountStatus status;
  final DateTime lastAuthenticatedAt;
  final DateTime lastSyncAt;
  final DateTime? tokenExpiry;
  final double? availableMargin;
  final double availableDemoMargin;
  final bool supportsOrders;
  final bool isSimulated;

  double? get marginIfKnown =>
      availableMargin ?? (isSimulated ? availableDemoMargin : null);

  bool get isUsableForOrders => status.isUsableForOrders && supportsOrders;

  String get displayLabel {
    final alias = accountAlias.trim();
    final client = brokerClientId.trim();
    if (alias.isEmpty && client.isEmpty) {
      return '$brokerName (#$id)';
    }
    if (alias.isEmpty) {
      return '$brokerName ($client)';
    }
    if (client.isEmpty) {
      return '$brokerName • $alias';
    }
    return '$brokerName • $alias ($client)';
  }

  String get shortAccountLabel {
    final alias = accountAlias.trim();
    final client = brokerClientId.trim();
    if (alias.isEmpty && client.isEmpty) {
      return '$brokerName #$id';
    }
    if (alias.isEmpty) {
      return client;
    }
    if (client.isEmpty) {
      return alias;
    }
    return '$alias ($client)';
  }

  ConnectedBrokerAccount copyWith({
    String? accountAlias,
    BrokerAccountStatus? status,
    DateTime? lastAuthenticatedAt,
    DateTime? lastSyncAt,
    DateTime? tokenExpiry,
    double? availableMargin,
    double? availableDemoMargin,
  }) {
    return ConnectedBrokerAccount(
      id: id,
      brokerCode: brokerCode,
      brokerName: brokerName,
      brokerClientId: brokerClientId,
      accountAlias: accountAlias ?? this.accountAlias,
      status: status ?? this.status,
      lastAuthenticatedAt: lastAuthenticatedAt ?? this.lastAuthenticatedAt,
      lastSyncAt: lastSyncAt ?? this.lastSyncAt,
      tokenExpiry: tokenExpiry ?? this.tokenExpiry,
      availableMargin: availableMargin ?? this.availableMargin,
      availableDemoMargin: availableDemoMargin ?? this.availableDemoMargin,
      isSimulated: isSimulated,
    );
  }
}

/// Shared broker connection repository abstraction for Account Management
/// and Trade account selection.
abstract class BrokerConnectionRepository extends ChangeNotifier {
  List<BrokerProviderInfo> get availableBrokers;

  List<ConnectedBrokerAccount> get accounts;

  List<ConnectedBrokerAccount> get usableAccounts;

  ConnectedBrokerAccount? findById(String accountId) {
    for (final account in accounts) {
      if (account.id == accountId) return account;
    }
    return null;
  }

  bool get isLoading;

  bool get hasLoaded => true;

  bool get isSimulatedMode => false;

  String? get errorMessage;

  Future<void> refresh();

  Future<BrokerAuthInitiation> initiateConnection({
    required String brokerCode,
    String accountAlias = '',
    String brokerClientId = '',
  }) {
    throw UnsupportedError(
      'Backend OAuth initiation is not implemented in this repository.',
    );
  }

  Future<ConnectedBrokerAccount> completeConnectionCallback({
    required String brokerCode,
    required String state,
    required String requestToken,
    String? brokerClientId,
    String? accountAlias,
  }) {
    throw UnsupportedError(
      'Backend OAuth callback completion is not implemented in this repository.',
    );
  }

  Future<ConnectedBrokerAccount> connectAccount({
    required String brokerCode,
    required String accountAlias,
    required String brokerClientId,
  });

  Future<ConnectedBrokerAccount> reconnectAccount(String accountId);

  Future<void> disconnectAccount(String accountId);

  void clearError();
}

@immutable
class BrokerAccountSummary {
  const BrokerAccountSummary({
    required this.accountId,
    required this.brokerCode,
    required this.brokerName,
    required this.accountAlias,
    required this.connectionState,
    required this.supportedExchanges,
    required this.supportedOrderTypes,
    required this.supportedProducts,
    this.availableMargin,
    this.availableDemoMargin = 0.0,
    this.isSimulated = false,
  });

  final String accountId;
  final String brokerCode;
  final String brokerName;
  final String accountAlias;
  final BrokerConnectionState connectionState;
  final List<String> supportedExchanges;
  final List<String> supportedOrderTypes;
  final List<String> supportedProducts;
  final double? availableMargin;
  final double availableDemoMargin;
  final bool isSimulated;

  double? get effectiveMargin =>
      availableMargin ?? (isSimulated ? availableDemoMargin : null);
}

/// Abstract adapter boundary separating WiseInvestor UI workflows from
/// backend-mediated broker execution adapters (e.g. Zerodha Kite).
abstract class BrokerGateway {
  BrokerAccountSummary getActiveAccount();

  bool get isSimulatedMode;
}

/// Production-path gateway backed by [BrokerConnectionRepository].
class ApiBrokerGateway implements BrokerGateway {
  const ApiBrokerGateway({this.connectionRepository});

  final BrokerConnectionRepository? connectionRepository;

  @override
  bool get isSimulatedMode => false;

  @override
  BrokerAccountSummary getActiveAccount() {
    final usable =
        connectionRepository?.usableAccounts ??
        const <ConnectedBrokerAccount>[];
    if (usable.isNotEmpty) {
      final first = usable.first;
      return BrokerAccountSummary(
        accountId: first.id,
        brokerCode: first.brokerCode,
        brokerName: first.brokerName,
        accountAlias: first.shortAccountLabel,
        connectionState: BrokerConnectionState.connected,
        supportedExchanges: const <String>['NSE', 'BSE', 'NFO'],
        supportedOrderTypes: const <String>['MARKET', 'LIMIT', 'SL', 'SL-M'],
        supportedProducts: const <String>['CNC', 'MIS', 'NRML'],
        availableMargin: first.availableMargin,
        isSimulated: false,
      );
    }
    return const BrokerAccountSummary(
      accountId: '',
      brokerCode: 'NONE',
      brokerName: 'No Broker Connected',
      accountAlias: 'Connect a supported broker account',
      connectionState: BrokerConnectionState.disconnected,
      supportedExchanges: <String>['NSE', 'BSE', 'NFO'],
      supportedOrderTypes: <String>['MARKET', 'LIMIT', 'SL', 'SL-M'],
      supportedProducts: <String>['CNC', 'MIS', 'NRML'],
      isSimulated: false,
    );
  }
}

/// Fallback production repository used when no live API client is injected.
class EmptyBrokerConnectionRepository extends BrokerConnectionRepository {
  EmptyBrokerConnectionRepository();

  static const List<BrokerProviderInfo> _catalog = <BrokerProviderInfo>[
    BrokerProviderInfo(
      brokerCode: 'ZERODHA',
      brokerName: 'Zerodha Kite Connect',
      tagline: 'Equity, F&O, and holdings sync via WiseInvestor Backend OAuth',
      isActive: false,
      isBackendAdapterReady: false,
      supportsOrders: true,
      supportsQuotes: true,
      supportsWebsocket: true,
      supportsEquity: true,
      supportsDerivatives: true,
      availabilityNote: 'Backend client required to check broker status',
    ),
  ];

  String? _errorMessage;

  @override
  List<BrokerProviderInfo> get availableBrokers =>
      List<BrokerProviderInfo>.unmodifiable(_catalog);

  @override
  List<ConnectedBrokerAccount> get accounts => const <ConnectedBrokerAccount>[];

  @override
  List<ConnectedBrokerAccount> get usableAccounts =>
      const <ConnectedBrokerAccount>[];

  @override
  bool get isLoading => false;

  @override
  String? get errorMessage => _errorMessage;

  @override
  void clearError() {
    if (_errorMessage != null) {
      _errorMessage = null;
      notifyListeners();
    }
  }

  @override
  Future<void> refresh() async {}

  @override
  Future<ConnectedBrokerAccount> connectAccount({
    required String brokerCode,
    required String accountAlias,
    required String brokerClientId,
  }) async {
    _errorMessage =
        'Authenticated API client is required to connect a broker account.';
    notifyListeners();
    throw StateError(_errorMessage!);
  }

  @override
  Future<ConnectedBrokerAccount> reconnectAccount(String accountId) async {
    _errorMessage =
        'Authenticated API client is required to reconnect a broker account.';
    notifyListeners();
    throw StateError(_errorMessage!);
  }

  @override
  Future<void> disconnectAccount(String accountId) async {
    _errorMessage =
        'Authenticated API client is required to disconnect a broker account.';
    notifyListeners();
    throw StateError(_errorMessage!);
  }
}

/// Local demonstration broker gateway for preview and test validation.
/// Never initiates external network calls or stores broker credentials.
class SimulatedBrokerGateway implements BrokerGateway {
  const SimulatedBrokerGateway();

  @override
  bool get isSimulatedMode => true;

  @override
  BrokerAccountSummary getActiveAccount() {
    return const BrokerAccountSummary(
      accountId: 'DEMO-SIM-001',
      brokerCode: 'SIMULATED',
      brokerName: 'Simulated account',
      accountAlias: 'Local simulated account',
      connectionState: BrokerConnectionState.simulatedDemo,
      supportedExchanges: <String>['NSE', 'BSE', 'NFO'],
      supportedOrderTypes: <String>['MARKET', 'LIMIT', 'SL', 'SL-M'],
      supportedProducts: <String>['CNC', 'MIS', 'NRML'],
      availableMargin: 500000.00,
      availableDemoMargin: 500000.00,
      isSimulated: true,
    );
  }
}
