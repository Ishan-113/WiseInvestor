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

  group('ApiClient request log redaction', () {
    const loggingConfig = AppConfig(
      environment: AppEnvironment.development,
      flavor: AppFlavor.user,
      apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
      enableLogging: true,
    );

    test('redacts callback query secrets and sensitive headers', () async {
      final logs = <String>[];
      final originalDebugPrint = debugPrint;
      debugPrint = (message, {wrapWidth}) {
        if (message != null) logs.add(message);
      };
      try {
        final apiClient = ApiClient(
          config: loggingConfig,
          authService: AuthService(),
          client: MockHttpClient((_) async => http.Response('{}', 200)),
        );
        await apiClient.get(
          'brokers/callback/?request_token=callback_req_secret&state=callback_state_secret'
          '&access_token=query_access_secret&refresh_token=query_refresh_secret'
          '&api_key=query_api_key_secret&api_secret=query_api_secret'
          '&token=query_token_secret&code=query_oauth_code_secret'
          '&authorization=query_auth_secret&ReQuEsT_ToKeN=mixed_case_secret'
          '&status=success&page=3',
          headers: const {
            'Authorization': 'Bearer header_auth_secret',
            'X-Access-Token': 'header_access_secret',
            'X-Client-Secret': 'header_client_secret',
            'X-API-Key': 'header_api_key_secret',
            'X-Trace-Id': 'trace-safe-42',
          },
        );
      } finally {
        debugPrint = originalDebugPrint;
      }

      final captured = logs.join('\n');
      for (final secret in const [
        'callback_req_secret',
        'callback_state_secret',
        'query_access_secret',
        'query_refresh_secret',
        'query_api_key_secret',
        'query_api_secret',
        'query_token_secret',
        'query_oauth_code_secret',
        'query_auth_secret',
        'mixed_case_secret',
        'header_auth_secret',
        'header_access_secret',
        'header_client_secret',
        'header_api_key_secret',
      ]) {
        expect(captured, isNot(contains(secret)));
      }
      expect(captured, contains('GET'));
      expect(captured, contains('/brokers/callback/'));
      expect(captured, contains('request_token=REDACTED'));
      expect(captured, contains('status=success'));
      expect(captured, contains('page=3'));
      expect(captured, contains('trace-safe-42'));
    });

    test('does not log credential setup request bodies', () async {
      final logs = <String>[];
      final originalDebugPrint = debugPrint;
      debugPrint = (message, {wrapWidth}) {
        if (message != null) logs.add(message);
      };
      try {
        final apiClient = ApiClient(
          config: loggingConfig,
          authService: AuthService(),
          client: MockHttpClient((_) async => http.Response('{}', 200)),
        );
        await apiClient.post(
          'brokers/zerodha/credentials/',
          body: const {
            'api_key': 'body_api_key_secret_94',
            'api_secret': 'body_api_secret_95',
            'account_alias': 'Primary Kite',
          },
        );
      } finally {
        debugPrint = originalDebugPrint;
      }

      final captured = logs.join('\n');
      expect(captured, contains('POST'));
      expect(captured, contains('/brokers/zerodha/credentials/'));
      expect(captured, isNot(contains('body_api_key_secret_94')));
      expect(captured, isNot(contains('body_api_secret_95')));
    });
  });
}
