import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:wise_investor/core/authentication/auth_service.dart';
import 'package:wise_investor/core/authentication/auth_session.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/network/api_client.dart';
import 'package:wise_investor/core/network/api_exception.dart';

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

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('AppConfig and Environment Configuration Tests', () {
    test(
      'AppConfig.fromEnvironment defaults to development flavor and base URL',
      () {
        final previousPlatform = debugDefaultTargetPlatformOverride;
        debugDefaultTargetPlatformOverride = TargetPlatform.windows;
        try {
          final config = AppConfig.fromEnvironment(flavor: AppFlavor.user);
          const apiBaseUrlOverride = String.fromEnvironment('API_BASE_URL');
          expect(config.environment, AppEnvironment.development);
          expect(config.flavor, AppFlavor.user);
          expect(
            config.apiBaseUrl,
            apiBaseUrlOverride.isNotEmpty
                ? apiBaseUrlOverride
                : 'http://127.0.0.1:8000/api/v1',
          );
          expect(config.enableLogging, isTrue);
        } finally {
          debugDefaultTargetPlatformOverride = previousPlatform;
        }
      },
    );

    test('Android emulator default uses the host gateway URL', () {
      final previousPlatform = debugDefaultTargetPlatformOverride;
      debugDefaultTargetPlatformOverride = TargetPlatform.android;
      try {
        const apiBaseUrlOverride = String.fromEnvironment('API_BASE_URL');
        final config = AppConfig.fromEnvironment(flavor: AppFlavor.user);
        expect(
          config.apiBaseUrl,
          apiBaseUrlOverride.isNotEmpty
              ? apiBaseUrlOverride
              : 'http://10.0.2.2:8000/api/v1',
        );
      } finally {
        debugDefaultTargetPlatformOverride = previousPlatform;
      }
    });
    test('AppConfig appTitle reflects flavor correctly', () {
      final userConfig = AppConfig.fromEnvironment(flavor: AppFlavor.user);
      final adminConfig = AppConfig.fromEnvironment(flavor: AppFlavor.admin);

      expect(userConfig.appTitle, 'WiseInvestor');
      expect(adminConfig.appTitle, 'WiseInvestor Admin');
    });
  });

  group('ApiClient URI and Header Construction Tests', () {
    late AuthService authService;
    late ApiClient apiClient;

    setUp(() {
      authService = AuthService();
      apiClient = ApiClient(
        config: const AppConfig(
          environment: AppEnvironment.development,
          flavor: AppFlavor.user,
          apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
        ),
        authService: authService,
      );
    });

    test('buildUri constructs relative endpoint URI correctly without prefix duplication', () {
      final uri = apiClient.buildUri('/auth/login/');
      expect(uri.toString(), 'http://127.0.0.1:8000/api/v1/auth/login/');

      // Test without leading slash
      final uriWithoutSlash = apiClient.buildUri('auth/register/');
      expect(
        uriWithoutSlash.toString(),
        'http://127.0.0.1:8000/api/v1/auth/register/',
      );
    });

    test('buildUri handles query parameters correctly', () {
      final uri = apiClient.buildUri(
        'portfolios/',
        queryParameters: {'page': '2', 'sort': 'desc'},
      );
      expect(
        uri.toString(),
        'http://127.0.0.1:8000/api/v1/portfolios/?page=2&sort=desc',
      );
    });

    test(
      'buildHeaders includes default headers and optional auth bearer token',
      () {
        final headersWithoutAuth = apiClient.buildHeaders(includeAuth: false);
        expect(headersWithoutAuth['Accept'], 'application/json');
        expect(headersWithoutAuth['Content-Type'], 'application/json');
        expect(headersWithoutAuth.containsKey('Authorization'), isFalse);

        authService.updateSession(
          const AuthSession(
            status: AuthStatus.authenticated,
            accessToken: 'test-jwt-token-xyz',
          ),
        );

        final headersWithAuth = apiClient.buildHeaders(includeAuth: true);
        expect(headersWithAuth['Authorization'], 'Bearer test-jwt-token-xyz');
      },
    );

    test('buildHeaders includes additional extra headers', () {
      final headers = apiClient.buildHeaders(
        extraHeaders: {'Idempotency-Key': 'uuid-1234'},
      );
      expect(headers['Idempotency-Key'], 'uuid-1234');
    });
  });

  group('ApiClient Response Parsing and Error Handling Tests', () {
    late AuthService authService;

    setUp(() {
      authService = AuthService();
    });

    test('parses backend success envelope correctly returning data', () async {
      final mockClient = MockHttpClient((request) async {
        return http.Response(
          jsonEncode({
            'success': true,
            'message': 'OK',
            'data': {'id': 42, 'name': 'Growth Portfolio'},
            'request_id': 'req-111',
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

      final result = await apiClient.get('portfolio/');
      expect(result, isA<Map<String, dynamic>>());
      expect(result['id'], 42);
      expect(result['name'], 'Growth Portfolio');
    });

    test(
      'handles raw JSON response correctly when envelope is absent',
      () async {
        final mockClient = MockHttpClient((request) async {
          return http.Response(jsonEncode({'access': 'token-abc'}), 200);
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

        final result = await apiClient.post(
          'auth/token/refresh/',
          body: {'refresh': 'ref'},
        );
        expect(result, isA<Map<String, dynamic>>());
        expect(result['access'], 'token-abc');
      },
    );

    test(
      'parses structured backend error envelope and throws ApiException',
      () async {
        final mockClient = MockHttpClient((request) async {
          return http.Response(
            jsonEncode({
              'success': false,
              'error': {
                'code': 'INVALID_CREDENTIALS',
                'message': 'Invalid email or password.',
                'details': null,
                'request_id': 'req-err-999',
              },
            }),
            401,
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

        expect(
          () async => await apiClient.post('auth/login/', body: {}),
          throwsA(
            isA<ApiException>()
                .having((e) => e.code, 'code', 'INVALID_CREDENTIALS')
                .having(
                  (e) => e.message,
                  'message',
                  'Invalid email or password.',
                )
                .having((e) => e.statusCode, 'statusCode', 401)
                .having((e) => e.requestId, 'requestId', 'req-err-999'),
          ),
        );
      },
    );

    test('handles network failure (SocketException) correctly', () async {
      final mockClient = MockHttpClient((request) async {
        throw const SocketException('No route to host');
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

      expect(
        () async => await apiClient.get('health/'),
        throwsA(
          isA<ApiException>().having((e) => e.code, 'code', 'NETWORK_ERROR'),
        ),
      );
    });
  });
}
