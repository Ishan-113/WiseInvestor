import 'dart:async';
import 'dart:convert';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:wise_investor/core/authentication/auth_service.dart';
import 'package:wise_investor/core/authentication/auth_session.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/services/app_bootstrap.dart';
import 'package:wise_investor/core/storage/secure_storage_service.dart';
import 'package:wise_investor/shared/authentication/auth_gate.dart';

const _memberships = [
  {
    'organization_id': 1,
    'organization_slug': 'ainextech',
    'organization_name': 'AiNextech',
    'is_active': true,
  },
  {
    'organization_id': 2,
    'organization_slug': 'rmb',
    'organization_name': 'RMB',
    'is_active': true,
    'is_default': true,
  },
];

http.Response _ok(Object data) => http.Response(
  jsonEncode({'success': true, 'data': data}),
  200,
  headers: {'content-type': 'application/json'},
);

String _token(DateTime deadline) {
  final payload = base64Url
      .encode(
        utf8.encode(
          jsonEncode({
            'session_expires_at': deadline.millisecondsSinceEpoch ~/ 1000,
          }),
        ),
      )
      .replaceAll('=', '');
  return 'fixture.$payload.signature';
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
    SharedPreferences.setMockInitialValues({
      'selected_organization_slug': 'rmb',
    });
  });

  AppBootstrap tab(String url, MockClient client) => AppBootstrap.initialize(
    flavor: AppFlavor.user,
    startupUri: Uri.parse(url),
    httpClientOverride: client,
  );

  test('path and legacy hash portal tabs restore separate token pairs and logout independently', () async {
    final requests = <String>[];
    MockClient client(String name) => MockClient((request) async {
      requests.add('${request.url.path}:${request.headers['Authorization']}');
      return _ok({
        'email': '$name@example.test',
        'roles': ['USER'],
        'organizations': _memberships,
      });
    });
    final alpha = tab(
      'https://example.test/p/ainextech/login',
      client('alpha'),
    );
    final beta = tab('https://example.test/#/p/rmb/landing', client('beta'));
    addTearDown(alpha.authService.dispose);
    addTearDown(beta.authService.dispose);
    await alpha.secureStorage.saveTokens(
      accessToken: 'alpha-access',
      refreshToken: 'alpha-refresh',
    );
    await beta.secureStorage.saveTokens(
      accessToken: 'beta-access',
      refreshToken: 'beta-refresh',
    );
    await alpha.initializeAuthentication();
    await beta.initializeAuthentication();
    alpha.organizationContext!.syncFromAuthenticatedSession(
      alpha.authService.session,
    );
    beta.organizationContext!.syncFromAuthenticatedSession(
      beta.authService.session,
    );
    expect(alpha.authService.session.user!['email'], 'alpha@example.test');
    expect(beta.authService.session.user!['email'], 'beta@example.test');
    expect(
      alpha.organizationContext!.selectedSlug,
      'ainextech',
    ); // Not the default membership.
    expect(beta.organizationContext!.selectedSlug, 'rmb');
    await alpha.authService.logout();
    expect(alpha.authService.isAuthenticated, isFalse);
    expect(await alpha.secureStorage.getAccessToken(), isNull);
    expect(await beta.secureStorage.getAccessToken(), 'beta-access');
    expect(beta.authService.isAuthenticated, isTrue);
    expect(requests, contains('/api/v1/auth/logout/:Bearer alpha-access'));
    final reopened = tab(
      'https://example.test/p/ainextech/login',
      client('alpha'),
    );
    addTearDown(reopened.authService.dispose);
    await reopened.initializeAuthentication();
    expect(reopened.authService.isAuthenticated, isFalse);
  });

  test('unrelated restored profile cannot become a scoped session', () async {
    final alpha = tab(
      'https://example.test/p/ainextech/login',
      MockClient((request) async {
        return _ok({
          'email': 'fixture@example.test',
          'organizations': [_memberships.last],
        });
      }),
    );
    addTearDown(alpha.authService.dispose);
    await alpha.secureStorage.saveTokens(
      accessToken: 'unexpected-access',
      refreshToken: 'unexpected-refresh',
    );
    await alpha.initializeAuthentication();
    expect(alpha.authService.isAuthenticated, isFalse);
    expect(await alpha.secureStorage.getAccessToken(), isNull);
  });

  test('expired stored session does not contact backend or restore', () async {
    int calls = 0;
    final alpha = tab(
      'https://example.test/p/ainextech/login',
      MockClient((request) async {
        calls++;
        return _ok({});
      }),
    );
    addTearDown(alpha.authService.dispose);
    final expired = _token(DateTime.now().subtract(const Duration(minutes: 1)));
    await alpha.secureStorage.saveTokens(
      accessToken: expired,
      refreshToken: expired,
    );
    await alpha.initializeAuthentication();
    expect(alpha.authService.isAuthenticated, isFalse);
    expect(calls, 0);
    expect(await alpha.secureStorage.getRefreshToken(), isNull);
  });

  test(
    'refresh response arriving after logout cannot repopulate scoped storage',
    () async {
      final pending = Completer<http.Response>();
      final requested = Completer<void>();
      final alpha = tab(
        'https://example.test/p/ainextech/login',
        MockClient((request) async {
          if (request.url.path.endsWith('/token/refresh/')) {
            requested.complete();
            return pending.future;
          }
          return _ok({});
        }),
      );
      addTearDown(alpha.authService.dispose);
      await alpha.secureStorage.saveTokens(
        accessToken: 'old-access',
        refreshToken: 'old-refresh',
      );
      alpha.authService.updateSession(
        const AuthSession(
          status: AuthStatus.authenticated,
          accessToken: 'old-access',
          refreshToken: 'old-refresh',
        ),
      );
      final refreshing = alpha.authService.refreshSessionToken();
      await requested.future;
      await alpha.authService.logout();
      pending.complete(
        _ok({'access': 'rotated-access', 'refresh': 'rotated-refresh'}),
      );
      expect(await refreshing, isFalse);
      expect(alpha.authService.isAuthenticated, isFalse);
      expect(await alpha.secureStorage.getAccessToken(), isNull);
      expect(await alpha.secureStorage.getRefreshToken(), isNull);
    },
  );

  testWidgets('open tab leaves dashboard when absolute session timer expires', (
    tester,
  ) async {
    final auth = AuthService(
      secureStorage: SecureStorageService(initialValues: {}),
    );
    addTearDown(auth.dispose);
    final token = _token(DateTime.now().add(const Duration(seconds: 10)));
    auth.updateSession(
      AuthSession(
        status: AuthStatus.authenticated,
        accessToken: token,
        refreshToken: token,
      ),
    );
    await tester.pumpWidget(
      MaterialApp(
        home: AuthGate(
          authService: auth,
          builder: (_) => const Text('Dashboard fixture'),
          unauthenticatedBuilder: (_) => const Text('Sign in fixture'),
        ),
      ),
    );
    expect(find.text('Dashboard fixture'), findsOneWidget);
    await tester.pump(const Duration(seconds: 11));
    await tester.pumpAndSettle();
    expect(auth.isAuthenticated, isFalse);
    expect(find.text('Sign in fixture'), findsOneWidget);
  });
}
