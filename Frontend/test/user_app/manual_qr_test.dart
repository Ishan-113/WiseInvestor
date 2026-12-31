import 'dart:convert';

import 'package:file_selector/file_selector.dart';
import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:wise_investor/apps/user/account/screens/manual_qr_screen.dart';
import 'package:wise_investor/apps/user/account/screens/subscription_screen.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/network/api_client.dart';

import '../support/fake_auth_service.dart';

void main() {
  const slug = 'alpha';
  const reference = '550f09ef-8e95-47a4-ab79-b62dbdd36203';
  const config = AppConfig(
    environment: AppEnvironment.development,
    flavor: AppFlavor.user,
    apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
  );
  const receipt = {
    'gateway': 'MANUAL_QR',
    'reference': reference,
    'tier': 'GOLD',
    'amount': '1000.00',
    'currency': 'INR',
    'payee': 'Fixture Beneficiary',
  };
  const initial = {
    'mode': 'MANUAL_QR',
    'prices': {'GOLD': '1000.00'},
  };
  http.Response ok(Map data) =>
      http.Response(jsonEncode({'success': true, 'data': data}), 200);
  late FakeAuthService auth;
  setUp(() {
    auth = FakeAuthService(
      initialSession: FakeAuthService.authenticatedSession().copyWith(
        user: {
          'id': 7,
          'organizations': [
            {'organization_slug': slug, 'signup_plan_required': true},
          ],
        },
      ),
    );
  });

  testWidgets('server price, private upload, review and verified receipt', (
    tester,
  ) async {
    await tester.binding.setSurfaceSize(const Size(390, 940));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    var status = 'PENDING';
    var uploads = 0;
    const png =
        'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIW2NkYGD4DwABBAEAHnOcQAAAAABJRU5ErkJggg==';
    final api = ApiClient(
      config: config,
      authService: auth,
      client: MockClient((r) async {
        expect(r.headers['Authorization'], 'Bearer access-token');
        if (r.url.path.endsWith('start/')) {
          expect(jsonDecode(r.body), {
            'tier': 'GOLD',
            'organization_slug': slug,
          });
          return ok({
            ...receipt,
            'status': 'PENDING',
            'qr_png_base64': png,
            'expires_at': DateTime.now()
                .add(const Duration(minutes: 15))
                .toIso8601String(),
          });
        }
        expect(r.url.path, endsWith('proof/$reference/'));
        if (r.method == 'POST') {
          uploads++;
          final body = latin1.decode(r.bodyBytes);
          expect(body, contains('name="screenshot"'));
          expect(body, contains('alpha'));
          expect(body, contains('123456789012'));
          status = 'REVIEW_REQUIRED';
        } else {
          expect(r.url.queryParameters['organization_slug'], slug);
        }
        return ok({
          ...receipt,
          'status': status,
          'proof_submitted': true,
          if (status == 'CAPTURED') ...{
            'current_tier': 'GOLD',
            'paid_at': '2026-12-28T10:34:00Z',
          },
        });
      }),
    );
    await tester.pumpWidget(
      MaterialApp(
        home: ManualQrScreen(
          client: api,
          slug: slug,
          organization: 'Alpha · Test workspace',
          tier: 'GOLD',
          initial: initial,
          pickImage: () async =>
              XFile.fromData(base64Decode(png), name: 'synthetic.png'),
        ),
      ),
    );
    await tester.tap(find.text('Show payment QR'));
    await tester.pumpAndSettle();
    expect(find.text('INR 1000.00'), findsOneWidget);
    expect(find.byType(Image), findsOneWidget);
    await tester.tap(find.text('Submit for review'));
    await tester.pumpAndSettle();
    expect(uploads, 0);
    await tester.enterText(find.byType(TextField), '123456789012');
    await tester.tap(find.text('Attach screenshot'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Submit for review'));
    await tester.pumpAndSettle();
    expect(uploads, 1);
    expect(find.text('Proof received'), findsOneWidget);
    expect(auth.session.signupPlanTierFor(slug), isNull);
    status = 'CAPTURED';
    await tester.tap(find.text('Check payment status'));
    await tester.pumpAndSettle();
    expect(find.text('Payment verified'), findsOneWidget);
    await tester.tap(find.text('Continue'));
    await tester.pumpAndSettle();
    expect(auth.session.signupPlanTierFor(slug), 'GOLD');
  });

  testWidgets('resume earlier expired request without a new payment', (
    tester,
  ) async {
    final api = ApiClient(
      config: config,
      authService: auth,
      client: MockClient((r) async {
        expect(r.url.path, endsWith('proof/$reference/'));
        return ok({...receipt, 'status': 'EXPIRED'});
      }),
    );
    await tester.pumpWidget(
      MaterialApp(
        home: HostedPaymentScreen(
          apiClient: api,
          organizationSlug: slug,
          tier: 'SILVER',
          amount: 500,
          load: (_) async => {...initial, ...receipt},
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('INR 1000.00'), findsOneWidget);
    expect(find.byType(Image), findsNothing);
    expect(find.text('Submit for review'), findsOneWidget);
    expect(find.text('Close unpaid request'), findsOneWidget);
    expect(find.textContaining('Do not pay again'), findsOneWidget);
  });
  testWidgets('payment history reloads on returning from verified receipt', (
    tester,
  ) async {
    var status = 'REVIEW_REQUIRED';
    var historyLoads = 0;
    final api = ApiClient(
      config: config,
      authService: auth,
      client: MockClient((request) async {
        expect(request.url.path, endsWith('proof/$reference/'));
        return ok({
          ...receipt,
          'status': status,
          'proof_submitted': true,
          if (status == 'CAPTURED') ...{
            'current_tier': 'GOLD',
            'paid_at': '2026-12-28T10:34:00Z',
          },
        });
      }),
    );
    await tester.pumpWidget(
      MaterialApp(
        home: PaymentHistoryScreen(
          apiClient: api,
          slug: slug,
          organization: 'Fixture Alpha',
          load: () async {
            historyLoads++;
            return [
              {...receipt, 'status': status},
            ];
          },
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.textContaining('REVIEW_REQUIRED'), findsOneWidget);
    expect(historyLoads, 1);
    await tester.tap(find.byType(ListTile));
    await tester.pumpAndSettle();
    expect(find.text('Proof received'), findsOneWidget);
    status = 'CAPTURED';
    await tester.tap(find.text('Check payment status'));
    await tester.pumpAndSettle();
    expect(find.text('Payment verified'), findsOneWidget);
    await tester.tap(find.text('Continue'));
    await tester.pumpAndSettle();
    expect(find.textContaining('CAPTURED'), findsOneWidget);
    expect(find.textContaining('REVIEW_REQUIRED'), findsNothing);
    expect(historyLoads, 2);
  });

  testWidgets('desktop checkout stays within the viewport', (tester) async {
    await tester.binding.setSurfaceSize(const Size(1366, 940));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    const png =
        'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIW2NkYGD4DwABBAEAHnOcQAAAAABJRU5ErkJggg==';
    final api = ApiClient(
      config: config,
      authService: auth,
      client: MockClient(
        (request) async => ok({
          ...receipt,
          'status': 'PENDING',
          'qr_png_base64': png,
          'expires_at': DateTime.now()
              .add(const Duration(minutes: 15))
              .toIso8601String(),
        }),
      ),
    );
    await tester.pumpWidget(
      MaterialApp(
        home: ManualQrScreen(
          client: api,
          slug: slug,
          organization: 'Alpha · Test workspace',
          tier: 'GOLD',
          initial: initial,
        ),
      ),
    );
    await tester.tap(find.text('Show payment QR'));
    await tester.pumpAndSettle();
    expect(find.text('INR 1000.00'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
