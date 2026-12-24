import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:wise_investor/core/authentication/auth_api_service.dart';
import 'package:wise_investor/core/authentication/auth_service.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/network/api_client.dart';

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

  testWidgets('local login keeps a single slow OTP request alive', (
    tester,
  ) async {
    var requests = 0;
    final client = ApiClient(
      config: const AppConfig(
        environment: AppEnvironment.development,
        flavor: AppFlavor.user,
        apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
      ),
      authService: AuthService(),
      client: MockHttpClient((request) async {
        requests++;
        await Future<void>.delayed(const Duration(seconds: 35));
        return http.Response(
          jsonEncode({
            'success': true,
            'data': {'challenge': 'test-challenge'},
          }),
          200,
        );
      }),
    );
    final login = AuthApiService(apiClient: client).login(
      email: 'user@example.com',
      password: 'Password123!',
      organizationSlug: 'alpha',
    );
    final assertion = expectLater(
      login,
      completion(containsPair('challenge', 'test-challenge')),
    );
    await tester.pump();
    await tester.pump(const Duration(seconds: 35));
    await tester.pump();
    await assertion;
    expect(requests, 1);
  });

  group('AuthApiService Integration Tests', () {
    late AuthService authService;
    late MockHttpClient mockClient;
    late ApiClient apiClient;
    late AuthApiService authApiService;

    String? lastMethod;
    String? lastPath;
    Map<String, dynamic>? lastBody;
    Map<String, String>? lastHeaders;

    setUp(() {
      authService = AuthService();
      mockClient = MockHttpClient((request) async {
        lastMethod = request.method;
        lastPath = request.url.path;
        lastHeaders = Map<String, String>.from(request.headers);
        if (request is http.Request && request.body.isNotEmpty) {
          lastBody = jsonDecode(request.body) as Map<String, dynamic>;
        } else {
          lastBody = null;
        }

        return http.Response(
          jsonEncode({
            'success': true,
            'message': 'Success',
            'data': {'status': 'ok'},
            'request_id': 'req-test-123',
          }),
          200,
        );
      });

      apiClient = ApiClient(
        config: const AppConfig(
          environment: AppEnvironment.development,
          flavor: AppFlavor.user,
          apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
        ),
        authService: authService,
        client: mockClient,
      );

      authApiService = AuthApiService(apiClient: apiClient);
    });

    test('register calls /auth/register/ with correct payload', () async {
      await authApiService.register(
        firstName: 'Rahul',
        lastName: 'Verma',
        email: 'rahul@example.com',
        password: 'Password123!',
        mobile: '+919876543210',
        organizationSlug: 'ainextech',
      );

      expect(lastMethod, 'POST');
      expect(lastPath, '/api/v1/auth/register/');
      expect(lastBody?['first_name'], 'Rahul');
      expect(lastBody?['email'], 'rahul@example.com');
      expect(lastBody?['mobile'], '+919876543210');
      expect(lastBody?['organization_slug'], 'ainextech');
      expect(lastHeaders?['X-Organization-Slug'], 'ainextech');
    });

    test('verifyOtp calls /auth/verify-otp/', () async {
      await authApiService.verifyOtp(
        email: 'rahul@example.com',
        otp: '123456',
        organizationSlug: 'ainextech',
      );

      expect(lastMethod, 'POST');
      expect(lastPath, '/api/v1/auth/verify-otp/');
      expect(lastBody?['otp'], '123456');
      expect(lastBody?['organization_slug'], 'ainextech');
      expect(lastHeaders?['X-Organization-Slug'], 'ainextech');
    });

    test('resendOtp calls /auth/resend-otp/', () async {
      await authApiService.resendOtp(email: 'rahul@example.com');

      expect(lastMethod, 'POST');
      expect(lastPath, '/api/v1/auth/resend-otp/');
    });

    test('resend and password recovery carry the exact organization', () async {
      await authApiService.resendOtp(
        email: 'same@example.test',
        organizationSlug: 'alpha',
      );
      expect(lastHeaders?['X-Organization-Slug'], 'alpha');
      await authApiService.requestPasswordReset(
        email: 'same@example.test',
        organizationSlug: 'beta',
      );
      expect(lastHeaders?['X-Organization-Slug'], 'beta');
      await authApiService.confirmPasswordReset(
        email: 'same@example.test',
        otp: '111222',
        newPassword: 'FixturePassword123!',
        organizationSlug: 'beta',
      );
      expect(lastHeaders?['X-Organization-Slug'], 'beta');
    });

    test('login calls /auth/login/', () async {
      await authApiService.login(
        email: 'rahul@example.com',
        password: 'Password123!',
      );

      expect(lastMethod, 'POST');
      expect(lastPath, '/api/v1/auth/login/');
      expect(lastBody?['email'], 'rahul@example.com');
    });

    test('requestLoginOtp and verifyLoginOtp call correct endpoints', () async {
      await authApiService.requestLoginOtp(
        email: 'rahul@example.com',
        challenge: 'test-challenge',
      );
      expect(lastPath, '/api/v1/auth/login-otp/request/');

      await authApiService.verifyLoginOtp(
        email: 'rahul@example.com',
        otp: '654321',
        challenge: 'test-challenge',
      );
      expect(lastPath, '/api/v1/auth/login-otp/verify/');
    });

    test('googleAuth calls /auth/google/', () async {
      await authApiService.googleAuth(idToken: 'google-jwt-token');
      expect(lastPath, '/api/v1/auth/google/');
      expect(lastBody?['id_token'], 'google-jwt-token');
    });

    test('fetchMe calls /auth/me/', () async {
      await authApiService.fetchMe();
      expect(lastMethod, 'GET');
      expect(lastPath, '/api/v1/auth/me/');
    });

    test('refreshToken calls /auth/token/refresh/', () async {
      await authApiService.refreshToken(refreshToken: 'refresh-token-abc');
      expect(lastPath, '/api/v1/auth/token/refresh/');
      expect(lastBody?['refresh'], 'refresh-token-abc');
    });

    test('logout calls /auth/logout/', () async {
      await authApiService.logout(refreshToken: 'refresh-token-abc');
      expect(lastPath, '/api/v1/auth/logout/');
    });

    test('password reset and change password call correct endpoints', () async {
      await authApiService.requestPasswordReset(email: 'rahul@example.com');
      expect(lastPath, '/api/v1/auth/password-reset/request/');

      await authApiService.confirmPasswordReset(
        email: 'rahul@example.com',
        otp: '111222',
        newPassword: 'NewPassword123!',
      );
      expect(lastPath, '/api/v1/auth/password-reset/confirm/');

      await authApiService.changePassword(newPassword: 'NewPassword123!');
      expect(lastPath, '/api/v1/auth/change-password/');
    });
  });
}
