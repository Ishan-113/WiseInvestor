import 'package:flutter/foundation.dart';

/// Broker-independent execution & account adapter boundary for the User App.
///
/// Design rules:
/// - UI and trading repositories depend only on these canonical abstractions,
///   never on Zerodha-specific SDK types or endpoints.
/// - Broker authentication, API keys, secrets, and access tokens stay strictly
///   on the Django Backend (`apps/brokers` and `integrations/brokers`).
/// - Verified Backend endpoints for future wiring:
///   - `GET /api/v1/brokers/`
///   - `POST /api/v1/brokers/connect/`
///   - `GET /api/v1/brokers/callback/`
///   - `GET /api/v1/brokers/accounts/`
///   - `DELETE /api/v1/brokers/accounts/<account_id>/`
///   - `GET /api/v1/brokers/accounts/<account_id>/funds/`
enum BrokerConnectionState {
  simulatedDemo('Demo Simulation', 'Local simulation — no broker connected'),
  disconnected('Not Connected', 'Connect a supported broker via Backend'),
  connected('Connected', 'Authenticated via WiseInvestor Backend');

  const BrokerConnectionState(this.label, this.description);

  final String label;
  final String description;
}

/// Lifecycle status of a user's linked broker account, aligned with Backend
/// `UserBrokerAccount.is_connected` and `is_token_expired`.
enum BrokerAccountStatus {
  connected('Connected (Demo)', 'Active simulated session ready for review'),
  reconnectRequired(
    'Reconnect Required (Demo)',
    'Simulated session expired — reconnect before placing orders',
  ),
  disconnected('Disconnected', 'Account disconnected');

  const BrokerAccountStatus(this.label, this.description);

  final String label;
  final String description;

  bool get isUsableForOrders => this == BrokerAccountStatus.connected;
}

/// Supported broker provider catalog model aligned with Backend `BrokerSerializer`.
@immutable
class BrokerProviderInfo {
  const BrokerProviderInfo({
    required this.brokerCode,
    required this.brokerName,
    required this.tagline,
    required this.isEnabledForDemo,
    this.supportsOrders = true,
    this.supportsQuotes = true,
    this.supportsEquity = true,
    this.supportsDerivatives = true,
    this.availabilityNote = 'Simulated Demo Auth',
  });

  final String brokerCode;
  final String brokerName;
  final String tagline;
  final bool isEnabledForDemo;
  final bool supportsOrders;
  final bool supportsQuotes;
  final bool supportsEquity;
  final bool supportsDerivatives;
  final String availabilityNote;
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
    this.availableDemoMargin = 500000.00,
    this.isSimulated = true,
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
  final double availableDemoMargin;
  final bool isSimulated;

  bool get isUsableForOrders => status.isUsableForOrders;

  String get displayLabel {
    final alias = accountAlias.trim();
    if (alias.isEmpty) {
      return '$brokerName ($brokerClientId)';
    }
    return '$brokerName • $alias ($brokerClientId)';
  }

  String get shortAccountLabel {
    final alias = accountAlias.trim();
    if (alias.isEmpty) {
      return brokerClientId;
    }
    return '$alias ($brokerClientId)';
  }

  ConnectedBrokerAccount copyWith({
    String? accountAlias,
    BrokerAccountStatus? status,
    DateTime? lastAuthenticatedAt,
    DateTime? lastSyncAt,
    DateTime? tokenExpiry,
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

  bool get isLoading;

  String? get errorMessage;

  Future<void> refresh();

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
    this.availableDemoMargin = 500000.00,
    this.isSimulated = true,
  });

  final String accountId;
  final String brokerCode;
  final String brokerName;
  final String accountAlias;
  final BrokerConnectionState connectionState;
  final List<String> supportedExchanges;
  final List<String> supportedOrderTypes;
  final List<String> supportedProducts;
  final double availableDemoMargin;
  final bool isSimulated;
}

/// Abstract adapter boundary separating WiseInvestor UI workflows from
/// backend-mediated broker execution adapters (e.g. future Zerodha Kite).
abstract class BrokerGateway {
  BrokerAccountSummary getActiveAccount();

  bool get isSimulatedMode;
}

/// Local demonstration broker gateway for frontend validation.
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
      brokerName: 'Simulated Execution Sandbox',
      accountAlias: 'Demo Sandbox (No Live Broker)',
      connectionState: BrokerConnectionState.simulatedDemo,
      supportedExchanges: <String>['NSE', 'BSE', 'NFO'],
      supportedOrderTypes: <String>['MARKET', 'LIMIT', 'SL', 'SL-M'],
      supportedProducts: <String>['CNC', 'MIS', 'NRML'],
      availableDemoMargin: 500000.00,
      isSimulated: true,
    );
  }
}
