import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:wise_investor/core/authentication/auth_api_service.dart';
import 'package:wise_investor/core/authentication/auth_service.dart';
import 'package:wise_investor/core/authentication/auth_session.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/network/api_client.dart';
import 'package:wise_investor/core/network/api_exception.dart';
import 'package:wise_investor/core/storage/secure_storage_service.dart';

class _MockHttpClient extends http.BaseClient {
  _MockHttpClient(this.handler);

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

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  const config = AppConfig(
    environment: AppEnvironment.development,
    flavor: AppFlavor.user,
    apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
    enableLogging: false,
  );

  const accessKey = 'wise_investor_access_token';
  const refreshKey = 'wise_investor_refresh_token';

  http.Response errorEnvelope(
    int statusCode,
    String code,
    String message, {
    String requestId = 'req-err',
  }) {
    return http.Response(
      jsonEncode({
        'success': false,
        'error': {
          'code': code,
          'message': message,
          'details': null,
          'request_id': requestId,
        },
      }),
      statusCode,
    );
  }

  ({
    Map<String, String> storage,
    AuthService authService,
    ApiClient apiClient,
    AuthApiService authApiService,
  })
  buildHarness(
    Future<http.Response> Function(http.BaseRequest request) handler, {
    String accessToken = 'expired-access',
    String refreshToken = 'initial-refresh',
    bool authenticated = true,
  }) {
    final storage = <String, String>{
      if (accessToken.isNotEmpty) accessKey: accessToken,
      if (refreshToken.isNotEmpty) refreshKey: refreshToken,
    };
    final authService = AuthService(
      secureStorage: SecureStorageService(initialValues: storage),
    );
    if (authenticated) {
      authService.updateSession(
        AuthSession(
          status: AuthStatus.authenticated,
          accessToken: accessToken,
          refreshToken: refreshToken,
          role: 'USER',
          roles: const <String>['USER'],
          user: const <String, dynamic>{
            'id': 1,
            'email': 'investor@example.com',
            'is_verified': true,
            'is_active': true,
            'roles': <String>['USER'],
          },
        ),
      );
    }
    final apiClient = ApiClient(
      config: config,
      authService: authService,
      client: _MockHttpClient(handler),
    );
    final authApiService = AuthApiService(apiClient: apiClient);
    authService.setAuthApiService(authApiService);
    return (
      storage: storage,
      authService: authService,
      apiClient: apiClient,
      authApiService: authApiService,
    );
  }

  group('ApiClient centralized access-token refresh', () {
    test('scope lost during token rotation prevents mutation replay', () async {
      var valid = true;
      var submissions = 0;
      final h = buildHarness((request) async {
        if (request.url.path.endsWith('/auth/token/refresh/')) {
          valid = false;
          return http.Response(
            jsonEncode({
              'success': true,
              'data': {'access': 'rotated', 'refresh': 'next'},
            }),
            200,
          );
        }
        submissions++;
        return errorEnvelope(401, 'TOKEN_NOT_VALID', 'Expired');
      });
      await expectLater(
        h.apiClient.post('orders/21/cancel/', retryStillValid: () => valid),
        throwsA(isA<ApiException>()),
      );
      expect(valid, isFalse);
      expect(submissions, 1);
      expect(h.authService.accessToken, 'rotated');
    });

    test('refreshes expired access token once, retries protected request, and preserves rotated pair', () async {
      var portfolioCalls = 0;
      var refreshCalls = 0;
      final authHeaders = <String?>[];

      final h = buildHarness((request) async {
        if (request.url.path == '/api/v1/portfolio/') {
          portfolioCalls++;
          authHeaders.add(request.headers['Authorization']);
          if (portfolioCalls == 1) {
            return errorEnvelope(
              401,
              'TOKEN_NOT_VALID',
              'Given token not valid for any token type',
            );
          }
          return http.Response(
            jsonEncode({
              'success': true,
              'data': {'total_value': '125000.00'},
            }),
            200,
          );
        }
        if (request.url.path == '/api/v1/auth/token/refresh/') {
          refreshCalls++;
          final body = jsonDecode((request as http.Request).body) as Map;
          expect(body['refresh'], 'initial-refresh');
          return http.Response(
            jsonEncode({
              'success': true,
              'data': {
                'access': 'rotated-access-2',
                'refresh': 'rotated-refresh-2',
              },
            }),
            200,
          );
        }
        return http.Response('Unexpected ${request.url.path}', 404);
      });

      final data = await h.apiClient.get('/portfolio/');

      expect(data['total_value'], '125000.00');
      expect(portfolioCalls, 2);
      expect(refreshCalls, 1);
      expect(authHeaders, ['Bearer expired-access', 'Bearer rotated-access-2']);
      expect(h.authService.accessToken, 'rotated-access-2');
      expect(h.authService.refreshToken, 'rotated-refresh-2');
      expect(h.storage[accessKey], 'rotated-access-2');
      expect(h.storage[refreshKey], 'rotated-refresh-2');
    });

    test('concurrent protected requests share a single refresh operation and all retry once', () async {
      var refreshCalls = 0;
      final endpointAttempts = <String, int>{};

      final h = buildHarness((request) async {
        if (request.url.path == '/api/v1/auth/token/refresh/') {
          refreshCalls++;
          await Future<void>.delayed(const Duration(milliseconds: 20));
          return http.Response(
            jsonEncode({
              'success': true,
              'data': {
                'access': 'shared-new-access',
                'refresh': 'shared-new-refresh',
              },
            }),
            200,
          );
        }

        endpointAttempts[request.url.path] =
            (endpointAttempts[request.url.path] ?? 0) + 1;
        if (request.headers['Authorization'] != 'Bearer shared-new-access') {
          return errorEnvelope(
            401,
            'TOKEN_NOT_VALID',
            'Token is invalid or expired',
          );
        }
        return http.Response(
          jsonEncode({
            'success': true,
            'data': {'path': request.url.path},
          }),
          200,
        );
      });

      final results = await Future.wait([
        h.apiClient.get('/portfolio/'),
        h.apiClient.get('/orders/'),
        h.apiClient.post('/users/profile/', body: {'city': 'Mumbai'}),
      ]);

      expect(refreshCalls, 1);
      expect(endpointAttempts, {
        '/api/v1/portfolio/': 2,
        '/api/v1/orders/': 2,
        '/api/v1/users/profile/': 2,
      });
      expect(results[0]['path'], '/api/v1/portfolio/');
      expect(results[1]['path'], '/api/v1/orders/');
      expect(results[2]['path'], '/api/v1/users/profile/');
      expect(h.storage[refreshKey], 'shared-new-refresh');
    });

    test('delayed 401 arriving after concurrent refresh completed reuses rotated token without second refresh', () async {
      var refreshCalls = 0;
      var fastCalls = 0;
      var slowCalls = 0;
      final fastDone = Completer<void>();

      final h = buildHarness((request) async {
        if (request.url.path == '/api/v1/auth/token/refresh/') {
          refreshCalls++;
          return http.Response(
            jsonEncode({
              'success': true,
              'data': {
                'access': 'rotated-access',
                'refresh': 'rotated-refresh',
              },
            }),
            200,
          );
        }
        if (request.url.path == '/api/v1/fast/') {
          fastCalls++;
          if (fastCalls == 1) {
            return errorEnvelope(401, 'TOKEN_NOT_VALID', 'Expired');
          }
          if (!fastDone.isCompleted) fastDone.complete();
          return http.Response(
            jsonEncode({
              'success': true,
              'data': {'ok': 1},
            }),
            200,
          );
        }
        if (request.url.path == '/api/v1/slow/') {
          slowCalls++;
          if (slowCalls == 1) {
            await fastDone.future;
            return errorEnvelope(401, 'TOKEN_NOT_VALID', 'Expired');
          }
          expect(request.headers['Authorization'], 'Bearer rotated-access');
          return http.Response(
            jsonEncode({
              'success': true,
              'data': {'ok': 2},
            }),
            200,
          );
        }
        return http.Response('Not Found', 404);
      });

      final results = await Future.wait([
        h.apiClient.get('/fast/'),
        h.apiClient.get('/slow/'),
      ]);

      expect(refreshCalls, 1);
      expect(fastCalls, 2);
      expect(slowCalls, 2);
      expect(results[0]['ok'], 1);
      expect(results[1]['ok'], 2);
    });

    test('never retries login, registration, OTP, refresh, or logout endpoints automatically', () async {
      final callCounts = <String, int>{};

      final h = buildHarness((request) async {
        callCounts[request.url.path] = (callCounts[request.url.path] ?? 0) + 1;
        return errorEnvelope(401, 'AUTHENTICATION_FAILED', 'Unauthorized');
      });

      final endpoints = <({String path, bool includeAuth})>[
        (path: '/auth/login/', includeAuth: true),
        (path: '/auth/register/', includeAuth: true),
        (path: '/auth/verify-otp/', includeAuth: true),
        (path: '/auth/resend-otp/', includeAuth: true),
        (path: '/auth/login-otp/request/', includeAuth: true),
        (path: '/auth/login-otp/verify/', includeAuth: true),
        (path: '/auth/google/', includeAuth: true),
        (path: '/auth/token/refresh/', includeAuth: true),
        (path: '/auth/logout/', includeAuth: true),
        (path: '/auth/password-reset/request/', includeAuth: true),
        (path: '/auth/password-reset/confirm/', includeAuth: true),
      ];

      for (final ep in endpoints) {
        await expectLater(
          () => h.apiClient.post(
            ep.path,
            body: const <String, dynamic>{},
            includeAuth: ep.includeAuth,
          ),
          throwsA(isA<ApiException>()),
        );
      }

      for (final ep in endpoints) {
        expect(
          callCounts['/api/v1${ep.path}'],
          1,
          reason: '${ep.path} must never be retried or trigger refresh',
        );
      }
      expect(h.authService.isAuthenticated, isTrue);
      expect(h.storage[refreshKey], 'initial-refresh');
    });

    test('preserves original 401 error and clears local auth on definitive refresh rejection', () async {
      var portfolioCalls = 0;
      var refreshCalls = 0;

      final h = buildHarness((request) async {
        if (request.url.path == '/api/v1/portfolio/') {
          portfolioCalls++;
          return errorEnvelope(
            401,
            'TOKEN_NOT_VALID',
            'Original access expired message',
            requestId: 'req-orig-401',
          );
        }
        if (request.url.path == '/api/v1/auth/token/refresh/') {
          refreshCalls++;
          return errorEnvelope(
            401,
            'TOKEN_NOT_VALID',
            'Refresh token blacklisted',
          );
        }
        return http.Response('Not Found', 404);
      });

      await expectLater(
        () => h.apiClient.get('/portfolio/'),
        throwsA(
          isA<ApiException>()
              .having((e) => e.statusCode, 'statusCode', 401)
              .having((e) => e.code, 'code', 'TOKEN_NOT_VALID')
              .having(
                (e) => e.message,
                'message',
                'Original access expired message',
              )
              .having((e) => e.requestId, 'requestId', 'req-orig-401'),
        ),
      );

      expect(portfolioCalls, 1);
      expect(refreshCalls, 1);
      expect(h.authService.isAuthenticated, isFalse);
      expect(h.storage, isEmpty);
    });

    test('preserves original 401 error and stored credentials when refresh fails transiently', () async {
      final transientScenarios = <Future<http.Response> Function()>[
        () async => throw const SocketException('Network down'),
        () async => throw TimeoutException('Timed out'),
        () async => errorEnvelope(500, 'INTERNAL_SERVER_ERROR', 'Server down'),
        () async => errorEnvelope(429, 'RATE_LIMIT_EXCEEDED', 'Too many'),
      ];

      for (final refreshFailure in transientScenarios) {
        var portfolioCalls = 0;
        var refreshCalls = 0;

        final h = buildHarness((request) async {
          if (request.url.path == '/api/v1/portfolio/') {
            portfolioCalls++;
            return errorEnvelope(
              401,
              'TOKEN_NOT_VALID',
              'Original access expired',
              requestId: 'req-orig',
            );
          }
          if (request.url.path == '/api/v1/auth/token/refresh/') {
            refreshCalls++;
            return refreshFailure();
          }
          return http.Response('Not Found', 404);
        });

        await expectLater(
          () => h.apiClient.get('/portfolio/'),
          throwsA(
            isA<ApiException>()
                .having((e) => e.statusCode, 'statusCode', 401)
                .having((e) => e.message, 'message', 'Original access expired')
                .having((e) => e.requestId, 'requestId', 'req-orig'),
          ),
        );

        expect(portfolioCalls, 1);
        expect(refreshCalls, 1);
        expect(h.authService.isAuthenticated, isTrue);
        expect(h.storage[accessKey], 'expired-access');
        expect(h.storage[refreshKey], 'initial-refresh');
      }
    });

    test('prevents infinite refresh loops when retried request also returns definitive 401', () async {
      var portfolioCalls = 0;
      var refreshCalls = 0;

      final h = buildHarness((request) async {
        if (request.url.path == '/api/v1/portfolio/') {
          portfolioCalls++;
          return errorEnvelope(
            401,
            'AUTHENTICATION_FAILED',
            'User is inactive',
          );
        }
        if (request.url.path == '/api/v1/auth/token/refresh/') {
          refreshCalls++;
          return http.Response(
            jsonEncode({
              'success': true,
              'data': {'access': 'new-access', 'refresh': 'new-refresh'},
            }),
            200,
          );
        }
        return http.Response('Not Found', 404);
      });

      await expectLater(
        () => h.apiClient.get('/portfolio/'),
        throwsA(
          isA<ApiException>()
              .having((e) => e.statusCode, 'statusCode', 401)
              .having((e) => e.code, 'code', 'AUTHENTICATION_FAILED'),
        ),
      );

      expect(portfolioCalls, 2);
      expect(refreshCalls, 1);
      expect(h.authService.isAuthenticated, isFalse);
      expect(h.storage, isEmpty);
    });

    test('preserves rotated refresh-token pair if retried request fails with transient or 403 error', () async {
      for (final retryStatus in [500, 429, 403]) {
        var portfolioCalls = 0;
        var refreshCalls = 0;

        final h = buildHarness((request) async {
          if (request.url.path == '/api/v1/admin/users/') {
            portfolioCalls++;
            if (portfolioCalls == 1) {
              return errorEnvelope(401, 'TOKEN_NOT_VALID', 'Expired');
            }
            return errorEnvelope(
              retryStatus,
              retryStatus == 403 ? 'PERMISSION_DENIED' : 'SERVER_ERR',
              'Post-refresh error',
            );
          }
          if (request.url.path == '/api/v1/auth/token/refresh/') {
            refreshCalls++;
            return http.Response(
              jsonEncode({
                'success': true,
                'data': {
                  'access': 'rotated-access',
                  'refresh': 'rotated-refresh',
                },
              }),
              200,
            );
          }
          return http.Response('Not Found', 404);
        });

        await expectLater(
          () => h.apiClient.get('/admin/users/'),
          throwsA(
            isA<ApiException>().having(
              (e) => e.statusCode,
              'statusCode',
              retryStatus,
            ),
          ),
        );

        expect(portfolioCalls, 2);
        expect(refreshCalls, 1);
        expect(h.authService.isAuthenticated, isTrue);
        expect(h.authService.accessToken, 'rotated-access');
        expect(h.authService.refreshToken, 'rotated-refresh');
        expect(h.storage[accessKey], 'rotated-access');
        expect(h.storage[refreshKey], 'rotated-refresh');
      }
    });

    test('does not refresh or clear session on 403 PERMISSION_DENIED or 401 INVALID_CURRENT_PASSWORD', () async {
      var refreshCalls = 0;
      final h = buildHarness((request) async {
        if (request.url.path == '/api/v1/auth/token/refresh/') {
          refreshCalls++;
          return http.Response('{}', 500);
        }
        if (request.url.path == '/api/v1/auth/roles/') {
          return errorEnvelope(
            403,
            'PERMISSION_DENIED',
            'You do not have permission to perform this action.',
          );
        }
        if (request.url.path == '/api/v1/auth/change-password/') {
          return errorEnvelope(
            401,
            'INVALID_CURRENT_PASSWORD',
            'Current password is incorrect.',
          );
        }
        return http.Response('Not Found', 404);
      });

      await expectLater(
        () => h.apiClient.get('/auth/roles/'),
        throwsA(
          isA<ApiException>()
              .having((e) => e.statusCode, 'statusCode', 403)
              .having((e) => e.code, 'code', 'PERMISSION_DENIED'),
        ),
      );

      await expectLater(
        () => h.authApiService.changePassword(
          currentPassword: 'wrong',
          newPassword: 'NewStrongPassword!1',
        ),
        throwsA(
          isA<ApiException>()
              .having((e) => e.statusCode, 'statusCode', 401)
              .having((e) => e.code, 'code', 'INVALID_CURRENT_PASSWORD'),
        ),
      );

      expect(refreshCalls, 0);
      expect(h.authService.isAuthenticated, isTrue);
      expect(h.storage[refreshKey], 'initial-refresh');
    });

    test('does not refresh or retry if session generation changes while request is in flight', () async {
      var refreshCalls = 0;
      var requestCalls = 0;
      late AuthService authService;

      final h = buildHarness((request) async {
        if (request.url.path == '/api/v1/auth/token/refresh/') {
          refreshCalls++;
          return http.Response('{}', 200);
        }
        if (request.url.path == '/api/v1/portfolio/') {
          requestCalls++;
          await authService.clearSession();
          return errorEnvelope(401, 'TOKEN_NOT_VALID', 'Expired');
        }
        return http.Response('OK', 200);
      });
      authService = h.authService;

      await expectLater(
        () => h.apiClient.get('/portfolio/'),
        throwsA(
          isA<ApiException>().having((e) => e.statusCode, 'statusCode', 401),
        ),
      );

      expect(requestCalls, 1);
      expect(refreshCalls, 0);
      expect(h.authService.isAuthenticated, isFalse);
    });
  });
}
