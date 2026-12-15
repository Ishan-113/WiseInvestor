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
  );

  const accessKey = 'wise_investor_access_token';
  const refreshKey = 'wise_investor_refresh_token';

  Map<String, String> initialTokens() => <String, String>{
    accessKey: 'stored-access',
    refreshKey: 'stored-refresh',
  };

  AuthService buildService({
    required Map<String, String> storage,
    required Future<http.Response> Function(http.BaseRequest request) handler,
    bool authenticatedSession = true,
  }) {
    final service = AuthService(
      secureStorage: SecureStorageService(initialValues: storage),
    );
    if (authenticatedSession) {
      service.updateSession(
        const AuthSession(
          status: AuthStatus.authenticated,
          accessToken: 'stored-access',
          refreshToken: 'stored-refresh',
        ),
      );
    }
    final client = ApiClient(
      config: config,
      authService: service,
      client: _MockHttpClient(handler),
    );
    service.setAuthApiService(AuthApiService(apiClient: client));
    return service;
  }

  http.Response errorResponse(int statusCode, String code, String message) =>
      http.Response(
        jsonEncode({
          'success': false,
          'error': {
            'code': code,
            'message': message,
            'details': null,
            'request_id': 'req-refresh-test',
          },
        }),
        statusCode,
      );

  group('Refresh failure classification', () {
    test(
      'definitive refresh rejection clears credentials and session',
      () async {
        final storage = initialTokens();
        final service = buildService(
          storage: storage,
          handler: (_) async => errorResponse(
            401,
            'TOKEN_NOT_VALID',
            'Token is invalid or expired',
          ),
        );

        final result = await service.refreshSessionToken();

        expect(result, isFalse);
        expect(service.isAuthenticated, isFalse);
        expect(storage, isEmpty);
      },
    );

    test('403 definitive authorization failure clears credentials', () async {
      final storage = initialTokens();
      final service = buildService(
        storage: storage,
        handler: (_) async =>
            errorResponse(403, 'PERMISSION_DENIED', 'Access denied.'),
      );

      final result = await service.refreshSessionToken();

      expect(result, isFalse);
      expect(storage, isEmpty);
      expect(service.isAuthenticated, isFalse);
    });

    test('network failure preserves stored tokens', () async {
      final storage = initialTokens();
      final service = buildService(
        storage: storage,
        handler: (_) async => throw const SocketException('No route to host'),
      );

      final result = await service.refreshSessionToken();

      expect(result, isFalse);
      expect(storage[accessKey], 'stored-access');
      expect(storage[refreshKey], 'stored-refresh');
      expect(service.isAuthenticated, isTrue);
    });

    test('timeout preserves stored tokens', () async {
      final storage = initialTokens();
      final service = buildService(
        storage: storage,
        handler: (_) async => throw TimeoutException(
          'Request timed out',
          const Duration(seconds: 1),
        ),
      );

      final result = await service.refreshSessionToken();

      expect(result, isFalse);
      expect(storage[accessKey], 'stored-access');
      expect(storage[refreshKey], 'stored-refresh');
    });

    test(
      'ApiClient exposes timeout as a distinct transient error code',
      () async {
        final service = AuthService(
          secureStorage: SecureStorageService(
            initialValues: <String, String>{},
          ),
        );
        final client = ApiClient(
          config: config,
          authService: service,
          client: _MockHttpClient(
            (_) async => throw TimeoutException(
              'Request timed out',
              const Duration(seconds: 1),
            ),
          ),
        );

        expect(
          () => client.get('health/'),
          throwsA(
            isA<ApiException>()
                .having((error) => error.code, 'code', 'TIMEOUT_ERROR')
                .having((error) => error.statusCode, 'statusCode', isNull),
          ),
        );
      },
    );

    test('temporary server error preserves stored tokens', () async {
      final storage = initialTokens();
      final service = buildService(
        storage: storage,
        handler: (_) async => errorResponse(
          500,
          'INTERNAL_SERVER_ERROR',
          'An unexpected internal error occurred.',
        ),
      );

      final result = await service.refreshSessionToken();

      expect(result, isFalse);
      expect(storage[accessKey], 'stored-access');
      expect(storage[refreshKey], 'stored-refresh');
    });

    test('rate limiting preserves stored tokens', () async {
      final storage = initialTokens();
      final service = buildService(
        storage: storage,
        handler: (_) async => errorResponse(
          429,
          'RATE_LIMIT_EXCEEDED',
          'Too many requests. Please try again later.',
        ),
      );

      final result = await service.refreshSessionToken();

      expect(result, isFalse);
      expect(storage[accessKey], 'stored-access');
      expect(storage[refreshKey], 'stored-refresh');
    });

    test(
      'malformed token pair is rejected without clearing credentials',
      () async {
        final storage = initialTokens();
        final service = buildService(
          storage: storage,
          handler: (_) async => http.Response(
            jsonEncode({
              'success': true,
              'data': {'access': 'partial-access-only'},
            }),
            200,
          ),
        );

        final result = await service.refreshSessionToken();

        expect(result, isFalse);
        expect(service.refreshToken, 'stored-refresh');
        expect(storage[refreshKey], 'stored-refresh');
        expect(storage[accessKey], 'stored-access');
      },
    );

    test('non-JSON refresh response is treated as transient', () async {
      final storage = initialTokens();
      final service = buildService(
        storage: storage,
        handler: (_) async =>
            http.Response('<html>temporarily unavailable</html>', 503),
      );

      final result = await service.refreshSessionToken();

      expect(result, isFalse);
      expect(storage[accessKey], 'stored-access');
      expect(storage[refreshKey], 'stored-refresh');
    });
  });

  group('Startup restoration failure handling', () {
    test(
      'transient profile failure keeps credentials but not authentication',
      () async {
        final storage = initialTokens();
        final service = buildService(
          storage: storage,
          authenticatedSession: false,
          handler: (_) async =>
              throw const SocketException('Connection refused'),
        );

        await service.restoreSession();

        expect(service.isAuthenticated, isFalse);
        expect(service.session.status, AuthStatus.restoring);
        expect(storage[accessKey], 'stored-access');
        expect(storage[refreshKey], 'stored-refresh');
      },
    );

    test(
      'definitive refresh rejection during startup clears credentials',
      () async {
        final storage = initialTokens();
        final service = buildService(
          storage: storage,
          authenticatedSession: false,
          handler: (request) async {
            if (request.url.path.endsWith('/auth/me/')) {
              return errorResponse(
                401,
                'AUTHENTICATION_FAILED',
                'Access token expired.',
              );
            }
            return errorResponse(
              401,
              'TOKEN_NOT_VALID',
              'Token is invalid or expired',
            );
          },
        );

        await service.restoreSession();

        expect(service.isAuthenticated, isFalse);
        expect(storage, isEmpty);
      },
    );

    test(
      'transient refresh failure keeps credentials for a later retry',
      () async {
        final storage = initialTokens();
        final service = buildService(
          storage: storage,
          authenticatedSession: false,
          handler: (request) async {
            if (request.url.path.endsWith('/auth/me/')) {
              return errorResponse(
                401,
                'AUTHENTICATION_FAILED',
                'Access token expired.',
              );
            }
            return errorResponse(
              500,
              'INTERNAL_SERVER_ERROR',
              'Server unavailable.',
            );
          },
        );

        await service.restoreSession();

        expect(service.isAuthenticated, isFalse);
        expect(service.session.status, AuthStatus.restoring);
        expect(storage[accessKey], 'stored-access');
        expect(storage[refreshKey], 'stored-refresh');
      },
    );

    test(
      'malformed profile response keeps credentials unauthenticated',
      () async {
        final storage = initialTokens();
        final service = buildService(
          storage: storage,
          authenticatedSession: false,
          handler: (_) async =>
              http.Response('<html>invalid profile payload</html>', 200),
        );

        await service.restoreSession();

        expect(service.isAuthenticated, isFalse);
        expect(service.session.status, AuthStatus.restoring);
        expect(storage[accessKey], 'stored-access');
        expect(storage[refreshKey], 'stored-refresh');
      },
    );

    test('successful refresh promotes the restored session after profile validation', () async {
      final storage = initialTokens();
      final service = buildService(
        storage: storage,
        authenticatedSession: false,
        handler: (request) async {
          if (request.url.path.endsWith('/auth/token/refresh/')) {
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
          if (request.headers['Authorization'] != 'Bearer rotated-access') {
            return errorResponse(
              401,
              'AUTHENTICATION_FAILED',
              'Access token expired.',
            );
          }
          return http.Response(
            jsonEncode({
              'success': true,
              'data': {
                'id': 7,
                'email': 'restored@example.com',
                'roles': ['USER'],
              },
            }),
            200,
          );
        },
      );

      await service.restoreSession();

      expect(service.isAuthenticated, isTrue);
      expect(service.accessToken, 'rotated-access');
      expect(service.session.role, 'USER');
      expect(storage[accessKey], 'rotated-access');
      expect(storage[refreshKey], 'rotated-refresh');
      expect(service.restoreErrorMessage, isNull);
      expect(service.isRestoringSession, isFalse);
    });

    test(
      'transient failure exposes restoreErrorMessage and clears it on retry',
      () async {
        final storage = initialTokens();
        var shouldFail = true;
        final service = buildService(
          storage: storage,
          authenticatedSession: false,
          handler: (_) async {
            if (shouldFail) {
              throw const SocketException('Connection refused');
            }
            return http.Response(
              jsonEncode({
                'success': true,
                'data': {
                  'id': 7,
                  'email': 'restored@example.com',
                  'roles': ['USER'],
                },
              }),
              200,
            );
          },
        );

        await service.restoreSession();

        expect(service.isAuthenticated, isFalse);
        expect(service.session.status, AuthStatus.restoring);
        expect(service.isRestoringSession, isFalse);
        expect(service.restoreErrorMessage, isNotNull);

        shouldFail = false;
        await service.restoreSession();

        expect(service.isAuthenticated, isTrue);
        expect(service.restoreErrorMessage, isNull);
        expect(service.isRestoringSession, isFalse);
      },
    );
  });
}
