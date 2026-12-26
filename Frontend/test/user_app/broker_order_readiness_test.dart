import 'package:flutter_test/flutter_test.dart';
import 'package:wise_investor/apps/user/shared/broker_boundary.dart';

ConnectedBrokerAccount account(
  String code, {
  bool orders = false,
  String ip = '',
  bool personal = false,
  BrokerAccountStatus status = BrokerAccountStatus.connected,
}) => ConnectedBrokerAccount(
  id: 'fixture',
  brokerCode: code,
  brokerName: code,
  brokerClientId: 'fixture',
  accountAlias: '',
  status: status,
  lastAuthenticatedAt: DateTime(2026),
  lastSyncAt: DateTime(2026),
  supportsOrders: orders,
  executionIp: ip,
  personalUpstox: personal,
);

void main() {
  test('connected account presents the actual reason without granting order access', () {
    expect(account('ZERODHA').orderReadinessMessage, contains('static IP'));
    expect(
      account('DHAN', ip: '192.0.2.1').orderReadinessMessage,
      contains('verified'),
    );
    expect(account('SHOONYA').orderReadinessMessage, contains('authorization'));
    expect(
      account('ANGELONE').orderReadinessMessage,
      contains('authorization'),
    );
    expect(account('GROWW').orderReadinessMessage, contains('integration'));
    expect(account('ALICEBLUE').orderReadinessMessage, contains('integration'));
    expect(
      account('UPSTOX', personal: true).orderReadinessMessage,
      contains('personal'),
    );
    expect(account('UPSTOX', personal: true).isUsableForOrders, isFalse);
    expect(
      account('ZERODHA', orders: true).orderReadinessLabel,
      'Order review available',
    );
    expect(
      account(
        'ZERODHA',
        orders: true,
        status: BrokerAccountStatus.reconnectRequired,
      ).orderReadinessLabel,
      'Reconnect to trade',
    );
  });
  test('provider catalog separates order-capable, approval-gated and unfinished integration', () {
    BrokerProviderInfo provider(String code, {bool orders = false}) =>
        BrokerProviderInfo(
          brokerCode: code,
          brokerName: code,
          tagline: '',
          supportsOrders: orders,
        );
    expect(
      provider('MOCK', orders: true).orderReadinessLabel,
      'Orders supported',
    );
    expect(
      provider('ZERODHA').orderReadinessLabel,
      'Verified account required',
    );
    expect(
      provider('SHOONYA').orderReadinessLabel,
      'Trading authorization required',
    );
    expect(provider('GROWW').orderReadinessLabel, 'Order integration pending');
    expect(provider('UPSTOX').orderReadinessLabel, 'Hosted approval required');
  });
}
