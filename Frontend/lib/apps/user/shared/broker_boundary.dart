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
///   - `GET /api/v1/brokers/accounts/`
///   - `GET /api/v1/brokers/accounts/<account_id>/funds/`
enum BrokerConnectionState {
  simulatedDemo('Demo Simulation', 'Local simulation — no broker connected'),
  disconnected('Not Connected', 'Connect a supported broker via Backend'),
  connected('Connected', 'Authenticated via WiseInvestor Backend');

  const BrokerConnectionState(this.label, this.description);

  final String label;
  final String description;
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

/// Local demonstration broker gateway for frontend Phase 7 + 8 validation.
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
