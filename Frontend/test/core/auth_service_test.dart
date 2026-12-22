import 'dart:convert';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:wise_investor/core/authentication/auth_api_service.dart';
import 'package:wise_investor/core/authentication/auth_service.dart';
import 'package:wise_investor/core/authentication/auth_session.dart';
import 'package:wise_investor/core/services/app_bootstrap.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/network/api_client.dart';
import 'package:wise_investor/core/storage/secure_storage_service.dart';

class MockHttpClient extends http.BaseClient {
  MockHttpClient(this.handler);
  final Future<http.Response> Function(http.BaseRequest request) handler;

  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) async {
    final response = await handler(request);
    return http.StreamedResponse(
      Stream.value(response.bodyBytes),
      response.statusCode,
      headers: response.headers,
      reasonPhrase: response.reasonPhrase,
    );
  }
}

class MockSecureStorage extends FlutterSecureStorage {
  MockSecureStorage([Map<String, String>? initialValues])
    : _store = initialValues ?? {};

  final Map<String, String> _store;

  @override
  Future<String?> read({
    required String key,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    WindowsOptions? wOptions,
    MacOsOptions? mOptions,
  }) async {
    return _store[key];
  }

  @override
  Future<void> write({
    required String key,
    required String? value,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    WindowsOptions? wOptions,
    MacOsOptions? mOptions,
  }) async {
    if (value != null) {
      _store[key] = value;
    } else {
      _store.remove(key);
    }
  }

  @override
  Future<void> delete({
    required String key,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    WindowsOptions? wOptions,
    MacOsOptions? mOptions,
  }) async {
    _store.remove(key);
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('AuthService Complete Lifecycle Tests', () {
    test('only the OTP step persists tokens and updates the session', () async {
      final secureStorage = SecureStorageService(storage: MockSecureStorage());
      final authService = AuthService(secureStorage: secureStorage);

      final mockClient = MockHttpClient((request) async {
        if (request.url.path.endsWith('/auth/login/')) {
          return http.Response(
            jsonEncode({
              'success': true,
              'data': {'challenge': 'test-challenge'},
            }),
            200,
          );
        }
        expect(jsonDecode((request as http.Request).body)['challenge'], 'test-challenge');
        return http.Response(
          jsonEncode({
            'success': true,
            'message': 'Login successful',
            'data': {
              'user': {
                'id': 1,
                'email': 'investor@wiseinvestor.com',
                'roles': ['USER'],
              },
              'tokens': {
                'access': 'access-token-123',
                'refresh': 'refresh-token-456',
              },
            },
          }),
          200,
        );
      });

      final apiClient = ApiClient(
        config: const AppConfig(
          environment: AppEnvironment.development,
          flavor: AppFlavor.user,
          apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
        ),
        authService: authService,
        client: mockClient,
      );

      final authApiService = AuthApiService(apiClient: apiClient);
      authService.setAuthApiService(authApiService);

      final challenge = await authService.login(
        email: 'investor@wiseinvestor.com',
        password: 'Password123!',
      );
      expect(authService.isAuthenticated, isFalse);
      expect(await secureStorage.getAccessToken(), isNull);
      await authService.verifyLoginOtp(
        email: 'investor@wiseinvestor.com',
        challenge: challenge,
        otp: '123456',
      );

      expect(authService.isAuthenticated, isTrue);
      expect(authService.accessToken, 'access-token-123');
      expect(authService.session.role, 'USER');
      expect(authService.session.roles, ['USER']);
      expect(await secureStorage.getAccessToken(), 'access-token-123');
      expect(await secureStorage.getRefreshToken(), 'refresh-token-456');
    });

    test('session restoration on startup loads stored tokens and fetches user profile', () async {
      final secureStorage = SecureStorageService(
        storage: MockSecureStorage({
          'wise_investor_access_token': 'saved-access-789',
          'wise_investor_refresh_token': 'saved-refresh-012',
        }),
      );
      final authService = AuthService(secureStorage: secureStorage);

      final mockClient = MockHttpClient((request) async {
        expect(request.url.path, '/api/v1/auth/me/');
        expect(request.headers['Authorization'], 'Bearer saved-access-789');
        return http.Response(
          jsonEncode({
            'success': true,
            'message': 'OK',
            'data': {
              'id': 2,
              'email': 'restored@wiseinvestor.com',
              'roles': ['ADMIN'],
            },
          }),
          200,
        );
      });

      final apiClient = ApiClient(
        config: const AppConfig(
          environment: AppEnvironment.development,
          flavor: AppFlavor.admin,
          apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
        ),
        authService: authService,
        client: mockClient,
      );

      final authApiService = AuthApiService(apiClient: apiClient);
      authService.setAuthApiService(authApiService);

      await authService.restoreSession();

      expect(authService.isAuthenticated, isTrue);
      expect(authService.accessToken, 'saved-access-789');
      expect(authService.session.role, 'ADMIN');
    });

    test('session restoration falls back to token refresh when access token is expired', () async {
      final secureStorage = SecureStorageService(
        storage: MockSecureStorage({
          'wise_investor_access_token': 'expired-access',
          'wise_investor_refresh_token': 'valid-refresh',
        }),
      );
      final authService = AuthService(secureStorage: secureStorage);

      int requestCount = 0;
      final mockClient = MockHttpClient((request) async {
        requestCount++;
        if (request.url.path == '/api/v1/auth/me/' && requestCount == 1) {
          return http.Response(
            jsonEncode({
              'success': false,
              'error': {'code': 'AUTHENTICATION_FAILED'},
            }),
            401,
          );
        }
        if (request.url.path == '/api/v1/auth/token/refresh/') {
          return http.Response(
            jsonEncode({
              'success': true,
              'data': {
                'access': 'new-access-token',
                'refresh': 'new-refresh-token',
              },
            }),
            200,
          );
        }
        if (request.url.path == '/api/v1/auth/me/' && requestCount >= 3) {
          return http.Response(
            jsonEncode({
              'success': true,
              'data': {
                'id': 5,
                'email': 'refreshed@wiseinvestor.com',
                'roles': ['USER'],
              },
            }),
            200,
          );
        }
        return http.Response('Not Found', 404);
      });

      final apiClient = ApiClient(
        config: const AppConfig(
          environment: AppEnvironment.development,
          flavor: AppFlavor.user,
          apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
        ),
        authService: authService,
        client: mockClient,
      );

      final authApiService = AuthApiService(apiClient: apiClient);
      authService.setAuthApiService(authApiService);

      await authService.restoreSession();

      expect(authService.isAuthenticated, isTrue);
      expect(authService.accessToken, 'new-access-token');
      expect(await secureStorage.getAccessToken(), 'new-access-token');
      expect(await secureStorage.getRefreshToken(), 'new-refresh-token');
    });

    test(
      'logout calls backend endpoint and clears local credentials',
      () async {
        final secureStorage = SecureStorageService(
          storage: MockSecureStorage({
            'wise_investor_access_token': 'token-a',
            'wise_investor_refresh_token': 'token-r',
          }),
        );
        final authService = AuthService(secureStorage: secureStorage);

        bool logoutCalled = false;
        final mockClient = MockHttpClient((request) async {
          if (request.url.path == '/api/v1/auth/logout/') {
            logoutCalled = true;
            return http.Response(jsonEncode({'success': true}), 200);
          }
          return http.Response('OK', 200);
        });

        final apiClient = ApiClient(
          config: const AppConfig(
            environment: AppEnvironment.development,
            flavor: AppFlavor.user,
            apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
          ),
          authService: authService,
          client: mockClient,
        );

        final authApiService = AuthApiService(apiClient: apiClient);
        authService.setAuthApiService(authApiService);

        // set initial session
        authService.updateSession(
          const AuthSession(
            status: AuthStatus.authenticated,
            accessToken: 'token-a',
            refreshToken: 'token-r',
          ),
        );

        await authService.logout();

        expect(logoutCalled, isTrue);
        expect(authService.isAuthenticated, isFalse);
        expect(await secureStorage.getAccessToken(), isNull);
        expect(await secureStorage.getRefreshToken(), isNull);
      },
    );

    test(
      'login OTP verification persists backend token pair and roles',
      () async {
        final storage = SecureStorageService(storage: MockSecureStorage());
        final service = AuthService(secureStorage: storage);
        final client = MockHttpClient(
          (request) async => http.Response(
            jsonEncode({
              'success': true,
              'data': {
                'user': {
                  'email': 'otp@example.com',
                  'roles': ['BROKER'],
                },
                'tokens': {'access': 'otp-access', 'refresh': 'otp-refresh'},
              },
            }),
            200,
          ),
        );
        final api = ApiClient(
          config: const AppConfig(
            environment: AppEnvironment.development,
            flavor: AppFlavor.user,
            apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
          ),
          authService: service,
          client: client,
        );
        service.setAuthApiService(AuthApiService(apiClient: api));

        await service.verifyLoginOtp(
          email: 'otp@example.com',
          challenge: 'test-challenge',
          otp: '123456',
        );

        expect(service.accessToken, 'otp-access');
        expect(service.session.roles, ['BROKER']);
        expect(await storage.getRefreshToken(), 'otp-refresh');
      },
    );

    test(
      'registration OTP verification rejects a response without tokens',
      () async {
        final storage = SecureStorageService(storage: MockSecureStorage());
        final service = AuthService(secureStorage: storage);
        final api = ApiClient(
          config: const AppConfig(
            environment: AppEnvironment.development,
            flavor: AppFlavor.user,
            apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
          ),
          authService: service,
          client: MockHttpClient(
            (request) async => http.Response(
              jsonEncode({
                'success': true,
                'data': {
                  'user': {'email': 'otp@example.com'},
                },
              }),
              200,
            ),
          ),
        );
        service.setAuthApiService(AuthApiService(apiClient: api));

        await expectLater(
          service.verifyOtp(email: 'otp@example.com', otp: '123456'),
          throwsA(isA<FormatException>()),
        );

        expect(service.isAuthenticated, isFalse);
        expect(await storage.getAccessToken(), isNull);
        expect(await storage.getRefreshToken(), isNull);
      },
    );

    test(
      'missing stored refresh token leaves the service unauthenticated',
      () async {
        final storage = SecureStorageService(
          initialValues: {'wise_investor_access_token': 'orphaned-access'},
        );
        final service = AuthService(secureStorage: storage);

        await service.restoreSession();

        expect(service.isAuthenticated, isFalse);
        expect(await storage.getAccessToken(), isNull);
      },
    );

    test('concurrent refresh calls share one rotation request', () async {
      final storage = SecureStorageService(
        initialValues: {
          'wise_investor_access_token': 'old-access',
          'wise_investor_refresh_token': 'old-refresh',
        },
      );
      final service = AuthService(secureStorage: storage);
      service.updateSession(
        const AuthSession(
          status: AuthStatus.authenticated,
          accessToken: 'old-access',
          refreshToken: 'old-refresh',
        ),
      );
      var refreshCalls = 0;
      final api = ApiClient(
        config: const AppConfig(
          environment: AppEnvironment.development,
          flavor: AppFlavor.user,
          apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
        ),
        authService: service,
        client: MockHttpClient((request) async {
          refreshCalls++;
          await Future<void>.delayed(const Duration(milliseconds: 10));
          return http.Response(
            jsonEncode({
              'success': true,
              'data': {'access': 'next-access', 'refresh': 'next-refresh'},
            }),
            200,
          );
        }),
      );
      service.setAuthApiService(AuthApiService(apiClient: api));

      final results = await Future.wait([
        service.refreshSessionToken(),
        service.refreshSessionToken(),
      ]);

      expect(results, [true, true]);
      expect(refreshCalls, 1);
      expect(await storage.getRefreshToken(), 'next-refresh');
    });

    test('registration does not authenticate without backend tokens', () async {
      final service = AuthService(
        secureStorage: SecureStorageService(storage: MockSecureStorage()),
      );
      final api = ApiClient(
        config: const AppConfig(
          environment: AppEnvironment.development,
          flavor: AppFlavor.user,
          apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
        ),
        authService: service,
        client: MockHttpClient(
          (request) async => http.Response(
            jsonEncode({
              'success': true,
              'data': {
                'user': {'email': 'new@example.com'},
              },
            }),
            201,
          ),
        ),
      );
      service.setAuthApiService(AuthApiService(apiClient: api));

      await service.register(
        firstName: 'New',
        email: 'new@example.com',
        password: 'Password123!',
      );

      expect(service.isAuthenticated, isFalse);
    });

    test('independent User and Admin bootstrap instances maintain separate session state', () async {
      final userBootstrap = AppBootstrap.initialize(flavor: AppFlavor.user);
      final adminBootstrap = AppBootstrap.initialize(flavor: AppFlavor.admin);

      expect(userBootstrap.authService.isAuthenticated, isFalse);
      expect(adminBootstrap.authService.isAuthenticated, isFalse);

      userBootstrap.authService.updateSession(
        const AuthSession(
          status: AuthStatus.authenticated,
          accessToken: 'user-token',
          role: 'USER',
        ),
      );

      expect(userBootstrap.authService.isAuthenticated, isTrue);
      expect(adminBootstrap.authService.isAuthenticated, isFalse);
    });
  });
}
