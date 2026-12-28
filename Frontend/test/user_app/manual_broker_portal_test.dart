import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/account/data/broker_repository.dart';
import 'package:wise_investor/apps/user/account/widgets/broker_connections_section.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/apps/user/shared/broker_boundary.dart';
import 'package:wise_investor/apps/user/shared/manual_broker_portal.dart';

class _RealModeFixtureRepository extends MockBrokerRepository {
  _RealModeFixtureRepository({required super.initialAccounts});

  @override
  bool get isSimulatedMode => false;
}

class _FailedRefreshRepository extends _RealModeFixtureRepository {
  _FailedRefreshRepository({required super.initialAccounts});

  bool failed = false;

  @override
  String? get errorMessage => failed ? 'fixture refresh failed' : null;

  @override
  Future<void> refresh() async {
    failed = true;
    notifyListeners();
  }
}

ConnectedBrokerAccount _account(
  String code, {
  bool supportsOrders = false,
  bool manualAllowed = true,
  bool simulated = false,
  BrokerAccountStatus status = BrokerAccountStatus.connected,
}) => ConnectedBrokerAccount(
  id: code,
  brokerCode: code,
  brokerName: code,
  brokerClientId: 'TEST-ID-1234',
  accountAlias: 'My trading account',
  status: status,
  lastAuthenticatedAt: DateTime(2026, 12, 28),
  lastSyncAt: DateTime(2026, 12, 28),
  supportsOrders: supportsOrders,
  manualOrderReviewAllowed: manualAllowed,
  isSimulated: simulated,
);

void main() {
  test(
    'only verified fixed HTTPS broker trading login URLs are allowlisted',
    () {
      const expected = {
        'ZERODHA': 'https://kite.zerodha.com/',
        'DHAN': 'https://web.dhan.co/',
        'SHOONYA': 'https://trade.shoonya.com/',
        'ANGELONE': 'https://www.angelone.in/login/',
        'angel_one': 'https://www.angelone.in/login/',
        'GROWW': 'https://groww.in/login',
        'ALICEBLUE': 'https://ant.aliceblueonline.com/',
        ' ALICE_BLUE ': 'https://ant.aliceblueonline.com/',
        'UPSTOX': 'https://pro.upstox.com/',
      };
      for (final entry in expected.entries) {
        final uri = manualBrokerPortalUri(entry.key);
        expect(uri.toString(), entry.value, reason: entry.key);
        expect(uri!.scheme, 'https');
        expect(uri.userInfo, isEmpty);
        expect(uri.hasQuery, isFalse);
        expect(uri.hasFragment, isFalse);
      }
      for (final code in [
        'MOCK',
        '',
        'UNKNOWN',
        'https://example.test',
        'GROWW?user=private',
      ]) {
        expect(manualBrokerPortalUri(code), isNull);
      }
    },
  );

  testWidgets(
    'connected read-only account offers explicit manual portal review',
    (tester) async {
      final repo = _RealModeFixtureRepository(
        initialAccounts: [_account('ALICEBLUE')],
      );
      addTearDown(repo.dispose);
      await tester.pumpWidget(
        MaterialApp(
          theme: UserTheme.light,
          home: Scaffold(
            body: SingleChildScrollView(
              child: BrokerConnectionsSection(brokerRepository: repo),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(repo.usableAccounts, isEmpty);
      final action = find.text('Review & Open Broker');
      expect(action, findsOneWidget);
      await tester.ensureVisible(action);
      await tester.tap(action);
      await tester.pumpAndSettle();
      expect(find.text('Trade on your broker website'), findsOneWidget);
      expect(
        find.textContaining('https://ant.aliceblueonline.com/'),
        findsOneWidget,
      );
      expect(
        find.textContaining('No order details or credentials'),
        findsOneWidget,
      );
      expect(find.text('Linked client ID: ****1234'), findsOneWidget);
      expect(
        find.descendant(
          of: find.byType(AlertDialog),
          matching: find.textContaining('TEST-ID-1234'),
        ),
        findsNothing,
      );
      expect(find.text('Open Broker Website'), findsOneWidget);
      expect(repo.usableAccounts, isEmpty);
    },
  );

  testWidgets(
    'failed fresh account verification cannot reuse stale permission',
    (tester) async {
      final repo = _FailedRefreshRepository(
        initialAccounts: [_account('ALICEBLUE')],
      );
      addTearDown(repo.dispose);
      await tester.pumpWidget(
        MaterialApp(
          theme: UserTheme.light,
          home: Scaffold(
            body: SingleChildScrollView(
              child: BrokerConnectionsSection(brokerRepository: repo),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      final action = find.text('Review & Open Broker');
      expect(action, findsOneWidget);
      await tester.tap(action);
      await tester.pumpAndSettle();
      expect(repo.accounts.single.manualOrderReviewAllowed, isTrue);
      expect(find.byType(AlertDialog), findsNothing);
      expect(find.text('Open Broker Website'), findsNothing);
      expect(find.text('Review & Open Broker'), findsNothing);
      expect(
        find.textContaining('Manual review access could not be verified'),
        findsOneWidget,
      );
    },
  );

  testWidgets(
    'manual handoff is not offered on demo, inactive or order-ready accounts',
    (tester) async {
      final repo = _RealModeFixtureRepository(
        initialAccounts: [
          _account('ALICEBLUE', simulated: true),
          _account('GROWW', status: BrokerAccountStatus.pending),
          _account('ZERODHA', supportsOrders: true),
          _account('UPSTOX', status: BrokerAccountStatus.disconnected),
          _account('UNKNOWN'),
          _account('DHAN', manualAllowed: false),
        ],
      );
      addTearDown(repo.dispose);
      await tester.pumpWidget(
        MaterialApp(
          theme: UserTheme.light,
          home: Scaffold(
            body: SingleChildScrollView(
              child: BrokerConnectionsSection(brokerRepository: repo),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Review & Open Broker'), findsNothing);
    },
  );
}
