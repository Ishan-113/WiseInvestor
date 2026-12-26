import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:wise_investor/core/authentication/auth_api_service.dart';
import 'package:wise_investor/core/authentication/auth_service.dart';
import 'package:wise_investor/core/authentication/auth_session.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/network/api_client.dart';
import 'package:wise_investor/core/storage/secure_storage_service.dart';

const _accessKey = 'wise_investor_access_token';
const _refreshKey = 'wise_investor_refresh_token';
const _profile = {
  'id': 7,
  'email': 'fixture@example.test',
  'roles': ['USER'],
  'organizations': [
    {'organization_slug': 'fixture-tenant', 'is_active': true},
  ],
};

class _TransientStorage extends SecureStorageService {
  _TransientStorage(Map<String, String> memory) : super(initialValues: memory);
  bool unavailable = true;
  int clears = 0;

  @override
  Future<String?> getAccessToken() async {
    if (unavailable) throw StateError('Synthetic secure storage read failure');
    return super.getAccessToken();
  }

  @override
  Future<void> clearTokens() async {
    clears++;
    return super.clearTokens();
  }
}

Map<String, String> _tokens() => {
  _accessKey: 'fixture-access',
  _refreshKey: 'fixture-refresh',
};

http.Response _ok(Object data) => http.Response(
  jsonEncode({'success': true, 'data': data}),
  200,
  headers: {'content-type': 'application/json'},
);

AuthService _service(SecureStorageService storage, MockClient client) {
  final service = AuthService(
    secureStorage: storage,
    tenantScope: 'fixture-tenant',
  );
  service.setAuthApiService(
    AuthApiService(
      apiClient: ApiClient(
        config: const AppConfig(
          environment: AppEnvironment.development,
          flavor: AppFlavor.user,
          apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
        ),
        authService: service,
        client: client,
      ),
    ),
  );
  return service;
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() => SharedPreferences.setMockInitialValues({}));

  test('explicit logout revokes a sibling rotation of the same login', () async {
    final memory = _tokens();
    memory[_refreshKey] =
        'fixture.${base64Url.encode(utf8.encode(jsonEncode({'jti': 'first-login'})))}.signature';
    String? revoked, bearer;
    final client = MockClient((request) async {
      if (request.url.path.endsWith('/refresh/')) {
        return _ok({'access': 'rotated-access', 'refresh': 'rotated-refresh'});
      }
      if (request.url.path.endsWith('/logout/')) {
        bearer = request.headers['Authorization'];
        revoked = jsonDecode(request.body)['refresh'];
      }
      return _ok(_profile);
    });
    final first = _service(SecureStorageService(initialValues: memory), client);
    final second = _service(
      SecureStorageService(initialValues: memory),
      client,
    );
    addTearDown(first.dispose);
    addTearDown(second.dispose);
    await first.restoreSession();
    await second.restoreSession();
    expect(await first.refreshSessionToken(), isTrue);
    await second.logout();
    expect(memory, isEmpty);
    expect(revoked, 'rotated-refresh');
    expect(bearer, 'Bearer rotated-access');
  });

  for (final logout in [false, true]) {
    test(
      'late refresh cannot undo a sibling tab action ${logout ? "logout" : "sign-in"}',
      () async {
        final memory = _tokens();
        final started = Completer<void>();
        final response = Completer<http.Response>();
        final client = MockClient((request) async {
          if (request.url.path.endsWith('/refresh/')) {
            started.complete();
            return response.future;
          }
          return _ok(_profile);
        });
        final first = _service(
          SecureStorageService(initialValues: memory),
          client,
        );
        final second = _service(
          SecureStorageService(initialValues: memory),
          client,
        );
        addTearDown(first.dispose);
        addTearDown(second.dispose);
        await first.restoreSession();
        await second.restoreSession();
        expect(first.isAuthenticated && second.isAuthenticated, isTrue);
        final refreshing = first.refreshSessionToken();
        await started.future;
        if (logout) {
          await second.logout();
        } else {
          memory.addAll({_accessKey: 'new-access', _refreshKey: 'new-refresh'});
          await second.clearSession();
        }
        response.complete(
          _ok({'access': 'late-access', 'refresh': 'late-refresh'}),
        );
        expect(await refreshing, isFalse);
        expect(first.isAuthenticated, isFalse);
        expect(
          memory,
          logout
              ? <String, String>{}
              : {_accessKey: 'new-access', _refreshKey: 'new-refresh'},
        );
      },
    );
  }

  test('a late profile cannot restore the previous tab identity', () async {
    final memory = _tokens();
    final auth = _service(
      SecureStorageService(initialValues: memory),
      MockClient((_) async {
        memory.addAll({_accessKey: 'new-access', _refreshKey: 'new-refresh'});
        return _ok(_profile);
      }),
    );
    addTearDown(auth.dispose);
    await auth.restoreSession();
    expect(auth.isAuthenticated, isFalse);
    expect(memory[_refreshKey], 'new-refresh');
  });

  test('temporary secure storage read failure preserves credentials and retry validates', () async {
    final memory = _tokens();
    final storage = _TransientStorage(memory);
    var profileChecks = 0;
    final auth = _service(
      storage,
      MockClient((request) async {
        expect(request.url.path, '/api/v1/auth/me/');
        expect(request.headers['Authorization'], 'Bearer fixture-access');
        profileChecks++;
        return _ok(_profile);
      }),
    );
    addTearDown(auth.dispose);

    await auth.restoreSession();
    expect(auth.isAuthenticated, isFalse);
    expect(memory, _tokens()); // The stored pair must not be discarded.
    expect(storage.clears, 0);
    expect(auth.session.status, AuthStatus.restoring);
    expect(auth.restoreErrorMessage, isNotNull);
    expect(profileChecks, 0);

    storage.unavailable = false;
    await auth.restoreSession();
    expect(auth.isAuthenticated, isTrue);
    expect(auth.session.user!['id'], 7);
    expect(profileChecks, 1);
  });

  test(
    'real sign-in OTP is needed after logout, not same-origin session reopen',
    () async {
      final memory = <String, String>{};
      final storage = SecureStorageService(initialValues: memory);
      int logins = 0, otps = 0, profileChecks = 0, logouts = 0;
      final client = MockClient((request) async {
        if (request.url.path.endsWith('/auth/login/')) {
          logins++;
          return _ok({'challenge': 'fixture-challenge'});
        }
        if (request.url.path.endsWith('/auth/login-otp/verify/')) {
          otps++;
          return _ok({
            'user': _profile,
            'tokens': {
              'access': 'fixture-access',
              'refresh': 'fixture-refresh',
            },
          });
        }
        if (request.url.path.endsWith('/auth/me/')) {
          profileChecks++;
          expect(request.headers['Authorization'], 'Bearer fixture-access');
          return _ok(_profile);
        }
        if (request.url.path.endsWith('/auth/logout/')) {
          logouts++;
          return _ok({});
        }
        throw StateError('Unexpected synthetic endpoint');
      });
      final first = _service(storage, client);
      addTearDown(first.dispose);
      final challenge = await first.login(
        email: 'fixture@example.test',
        password: 'fixture-password',
      );
      expect(first.isAuthenticated, isFalse);
      expect(memory, isEmpty);
      await first.verifyLoginOtp(
        email: 'fixture@example.test',
        challenge: challenge,
        otp: '123456',
      );
      expect(first.isAuthenticated, isTrue);
      final reopened = _service(storage, client);
      addTearDown(reopened.dispose);
      await reopened.restoreSession();
      expect(reopened.isAuthenticated, isTrue);
      expect((logins, otps, profileChecks), (1, 1, 1));
      await reopened.logout();
      expect(logouts, 1);
      expect(memory, isEmpty);
      final afterLogout = _service(storage, client);
      addTearDown(afterLogout.dispose);
      await afterLogout.restoreSession();
      expect(afterLogout.isAuthenticated, isFalse);
      expect((logins, otps, profileChecks), (1, 1, 1));
    },
  );
}
