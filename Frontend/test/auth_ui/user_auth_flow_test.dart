import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart' as http_testing;
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:wise_investor/apps/user/shared/signup_plan_gate.dart';
import 'package:wise_investor/apps/user/navigation/user_routes.dart';
import 'package:wise_investor/core/authentication/auth_session.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/network/api_client.dart';
import 'package:wise_investor/core/organizations/organization_api_service.dart';
import 'package:wise_investor/core/organizations/organization_context_controller.dart';
import 'package:wise_investor/core/organizations/organization_model.dart';
import 'package:wise_investor/shared/authentication/restoring_session_screen.dart';

import '../support/auth_ui_test_helpers.dart';
import '../support/fake_auth_service.dart';

const List<OrganizationSummary> _sampleOrgs = <OrganizationSummary>[
  OrganizationSummary(
    id: 1,
    name: 'Alpha Capital',
    slug: 'alpha-capital',
    code: 'ALPHA',
  ),
  OrganizationSummary(
    id: 2,
    name: 'Beta Wealth',
    slug: 'beta-wealth',
    code: 'BETA',
  ),
];

OrganizationContextController _seededOrgController({
  OrganizationSummary? selected,
}) {
  return OrganizationContextController(
    initialOrganizations: _sampleOrgs,
    initialSelectedOrganization: selected,
  );
}

Future<void> _selectOrgFromDropdown(
  WidgetTester tester,
  String organizationName,
) async {
  final dropdown = find.byType(DropdownButtonFormField<String>).first;
  await tester.ensureVisible(dropdown);
  await tester.tap(dropdown);
  await tester.pumpAndSettle();
  await tester.tap(find.text(organizationName).last);
  await tester.pumpAndSettle();
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{
      'broker_onboarding_skipped_test@example.com': true,
      'broker_onboarding_skipped_user@example.com': true,
      'broker_onboarding_skipped_aarav@example.com': true,
    });
  });

  testWidgets(
    'unauthenticated home shows the login screen, not protected content',
    (WidgetTester tester) async {
      final auth = FakeAuthService();
      final orgContext = _seededOrgController();
      addTearDown(orgContext.dispose);

      await tester.pumpWidget(
        authTestApp(
          authService: auth,
          flavor: AppFlavor.user,
          initialRoute: UserRoutes.login,
          organizationContext: orgContext,
        ),
      );
      await pumpAuthFrame(tester);

      expect(find.text('Sign in to your account'), findsOneWidget);
      expect(find.text('Organization'), findsOneWidget);
      expect(find.text('Portfolio Overview'), findsNothing);
      expect(find.text('Sign in with OTP'), findsNothing);
      expect(find.text('Explore as guest'), findsNothing);
      expect(find.text('Create an account'), findsOneWidget);
    },
  );

  testWidgets(
    'organization dropdown handles loading, error with retry, empty, and loaded states',
    (WidgetTester tester) async {
      final auth = FakeAuthService();
      var attempt = 0;
      final firstCall = Completer<http.Response>();

      final apiClient = ApiClient(
        config: const AppConfig(
          environment: AppEnvironment.development,
          flavor: AppFlavor.user,
          apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
        ),
        authService: auth,
        client: http_testing.MockClient((request) async {
          attempt++;
          if (attempt == 1) {
            return firstCall.future;
          }
          if (attempt == 2) {
            return http.Response(
              jsonEncode(<String, dynamic>{
                'success': false,
                'error': <String, dynamic>{
                  'code': 'INTERNAL_SERVER_ERROR',
                  'message': 'Organization directory failed.',
                },
              }),
              500,
              headers: const <String, String>{
                'content-type': 'application/json',
              },
            );
          }
          if (attempt == 3) {
            return http.Response(
              jsonEncode(<String, dynamic>{
                'success': true,
                'data': const <Map<String, dynamic>>[],
              }),
              200,
              headers: const <String, String>{
                'content-type': 'application/json',
              },
            );
          }
          return http.Response(
            jsonEncode(<String, dynamic>{
              'success': true,
              'data': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 1,
                  'name': 'Alpha Capital',
                  'slug': 'alpha-capital',
                  'code': 'ALPHA',
                },
              ],
            }),
            200,
            headers: const <String, String>{'content-type': 'application/json'},
          );
        }),
      );
      final orgContext = OrganizationContextController(
        apiService: OrganizationApiService(apiClient: apiClient),
      );
      addTearDown(orgContext.dispose);

      await tester.pumpWidget(
        authTestApp(
          authService: auth,
          flavor: AppFlavor.user,
          initialRoute: UserRoutes.login,
          organizationContext: orgContext,
        ),
      );
      await pumpAuthFrame(tester);

      // 1. Loading state
      expect(find.text('Loading organizations...'), findsOneWidget);

      // Complete first call with 500 -> error + Retry
      firstCall.complete(
        http.Response(
          jsonEncode(<String, dynamic>{
            'success': false,
            'error': <String, dynamic>{
              'code': 'INTERNAL_SERVER_ERROR',
              'message': 'Directory temporarily down.',
            },
          }),
          500,
          headers: const <String, String>{'content-type': 'application/json'},
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Directory temporarily down.'), findsOneWidget);
      expect(find.text('Retry'), findsOneWidget);

      // Tap Retry -> attempt 2 also fails -> tap Retry again -> attempt 3 returns empty
      await tapAuth(tester, find.text('Retry'));
      await tester.pumpAndSettle();
      expect(find.text('Organization directory failed.'), findsOneWidget);

      await tapAuth(tester, find.text('Retry'));
      await tester.pumpAndSettle();
      expect(
        find.text('No active organizations are available right now.'),
        findsOneWidget,
      );
      expect(find.text('Refresh'), findsOneWidget);

      // Tap Refresh -> attempt 4 returns Alpha Capital
      await tapAuth(tester, find.text('Refresh'));
      await tester.pumpAndSettle();
      expect(find.byType(DropdownButtonFormField<String>), findsOneWidget);
      await _selectOrgFromDropdown(tester, 'Alpha Capital');
      expect(orgContext.selectedOrganization?.slug, 'alpha-capital');
    },
  );

  testWidgets(
    'login requires organization selection before submitting credentials',
    (WidgetTester tester) async {
      final auth = FakeAuthService();
      final orgContext = _seededOrgController();
      addTearDown(orgContext.dispose);

      await tester.pumpWidget(
        authTestApp(
          authService: auth,
          flavor: AppFlavor.user,
          initialRoute: UserRoutes.login,
          organizationContext: orgContext,
        ),
      );
      await pumpAuthFrame(tester);

      await enterField(tester, 0, 'user@example.com');
      await enterField(tester, 1, 'Str0ngPass!');
      await tapAuth(tester, find.text('Sign in'));

      expect(find.text('Please select an organization.'), findsOneWidget);
      expect(auth.didCall('login'), isFalse);
      expect(find.text('Portfolio Overview'), findsNothing);
    },
  );

  testWidgets(
    'successful login passes selected organization and logout returns to organization landing',
    (WidgetTester tester) async {
      SharedPreferences.setMockInitialValues(<String, Object>{});

      final auth = FakeAuthService();
      final orgContext = OrganizationContextController(
        initialOrganizations: _sampleOrgs,
        apiService: OrganizationApiService(
          apiClient: ApiClient(
            config: AppConfig.fromEnvironment(flavor: AppFlavor.user),
            authService: auth,
            client: http_testing.MockClient(
              (request) async => http.Response(
                jsonEncode({
                  'success': true,
                  'data': [_sampleOrgs.first.toJson()],
                }),
                200,
              ),
            ),
          ),
        ),
      );
      addTearDown(orgContext.dispose);

      await tester.pumpWidget(
        authTestApp(
          authService: auth,
          flavor: AppFlavor.user,
          initialRoute: UserRoutes.login,
          organizationContext: orgContext,
        ),
      );
      await pumpAuthFrame(tester);

      await _selectOrgFromDropdown(tester, 'Alpha Capital');
      await enterField(tester, 0, 'user@example.com');
      await enterField(tester, 1, 'Str0ngPass!');
      await tapAuth(tester, find.text('Sign in'));

      expect(auth.call('login')?.values['email'], 'user@example.com');
      expect(auth.call('login')?.values['password'], 'Str0ngPass!');
      expect(auth.call('login')?.values['organizationSlug'], 'alpha-capital');
      expect(auth.isAuthenticated, isFalse);
      await tester.pumpAndSettle();
      expect(find.text('Verify your sign-in'), findsOneWidget);
      await enterField(tester, 0, '654321');
      await tapAuth(tester, find.text('Verify and sign in'));
      // The outgoing OTP route must not mount a second authenticated workspace.
      expect(find.byType(SignupPlanGate, skipOffstage: false), findsOneWidget);
      await tester.pumpAndSettle();
      expect(
        auth.call('verifyLoginOtp')?.values['challenge'],
        'test-login-challenge',
      );
      expect(
        auth.call('verifyLoginOtp')?.values['organizationSlug'],
        'alpha-capital',
      );

      await tester.pumpAndSettle();
      expect(find.text('Optional Broker Onboarding'), findsOneWidget);
      await tapAuth(tester, find.text("I'll do this later").first);
      await tester.pumpAndSettle();

      expect(find.text('Portfolio Overview'), findsOneWidget);
      expect(find.text('Sign in to your account'), findsNothing);

      await tapAuth(tester, find.byTooltip('Account menu'));
      await tester.pumpAndSettle();
      await tapAuth(tester, find.text('Sign Out'));
      await tester.pumpAndSettle();

      expect(auth.didCall('logout'), isTrue);
      expect(find.text('Portfolio preview'), findsOneWidget);
      expect(find.textContaining('Alpha Capital'), findsWidgets);
      expect(find.text('Sign in to your account'), findsNothing);
      expect(find.text('Portfolio Overview'), findsNothing);
    },
  );

  testWidgets(
    'registration requires organization selection before submitting',
    (WidgetTester tester) async {
      final auth = FakeAuthService();
      final orgContext = _seededOrgController();
      addTearDown(orgContext.dispose);

      await tester.pumpWidget(
        authTestApp(
          authService: auth,
          flavor: AppFlavor.user,
          initialRoute: UserRoutes.register,
          organizationContext: orgContext,
        ),
      );
      await pumpAuthFrame(tester);

      await enterField(tester, 0, 'Aarav');
      await enterField(tester, 2, 'aarav@example.com');
      await enterField(tester, 4, 'StrongPass1');
      await enterField(tester, 5, 'StrongPass1');
      await tapAuth(tester, find.text('Create account'));

      expect(find.text('Please select an organization.'), findsOneWidget);
      expect(auth.didCall('register'), isFalse);
    },
  );

  testWidgets(
    'selected organization is preserved across registration, OTP, and back to login',
    (WidgetTester tester) async {
      SharedPreferences.setMockInitialValues(<String, Object>{});

      final auth = FakeAuthService();
      final orgContext = _seededOrgController(selected: _sampleOrgs.last);
      addTearDown(orgContext.dispose);

      await tester.pumpWidget(
        authTestApp(
          authService: auth,
          flavor: AppFlavor.user,
          initialRoute: UserRoutes.login,
          organizationContext: orgContext,
        ),
      );
      await pumpAuthFrame(tester);

      await tapAuthNavigation(tester, find.text('Create an account'));
      expect(find.text('Register for WiseInvestor'), findsOneWidget);
      expect(find.text('Beta Wealth'), findsOneWidget);

      await enterField(tester, 0, 'Aarav');
      await enterField(tester, 1, 'Sharma');
      await enterField(tester, 2, 'aarav@example.com');
      await enterField(tester, 4, 'StrongPass1');
      await enterField(tester, 5, 'StrongPass1');
      await tapAuthNavigation(tester, find.text('Create account'));

      expect(auth.didCall('register'), isTrue);
      expect(auth.call('register')?.values['firstName'], 'Aarav');
      expect(auth.call('register')?.values['organizationSlug'], 'beta-wealth');
      expect(find.text('Confirm your email'), findsOneWidget);
      expect(find.text('Beta Wealth'), findsOneWidget);

      await enterField(tester, 0, '224466');
      await tapAuth(tester, find.text('Verify and sign in'));

      expect(auth.call('verifyOtp')?.values['purpose'], 'REGISTER_VERIFY');
      expect(auth.call('verifyOtp')?.values['otp'], '224466');
      expect(auth.call('verifyOtp')?.values['organizationSlug'], 'beta-wealth');

      await tester.pumpAndSettle();
      expect(find.text('Optional Broker Onboarding'), findsOneWidget);
      await tapAuth(tester, find.text("I'll do this later").first);
      await tester.pumpAndSettle();

      expect(find.text('Portfolio Overview'), findsOneWidget);
    },
  );

  testWidgets('registration OTP resend uses the REGISTER_VERIFY purpose', (
    WidgetTester tester,
  ) async {
    final auth = FakeAuthService();
    await tester.pumpWidget(
      authTestApp(
        authService: auth,
        flavor: AppFlavor.user,
        initialRoute: UserRoutes.registerOtp,
      ),
    );
    await pumpAuthFrame(tester);

    await tapAuth(tester, find.text('Resend code'));

    expect(auth.call('resendOtp')?.values['email'], '');
    expect(auth.call('resendOtp')?.values['purpose'], 'REGISTER_VERIFY');
    expect(find.text('Resend in 60s'), findsOneWidget);
  });

  testWidgets('direct OTP route cannot start a passwordless sign-in', (
    tester,
  ) async {
    final auth = FakeAuthService();
    await tester.pumpWidget(
      authTestApp(
        authService: auth,
        flavor: AppFlavor.user,
        initialRoute: UserRoutes.loginOtp,
      ),
    );
    await pumpAuthFrame(tester);
    expect(find.text('Sign in to your account'), findsOneWidget);
    expect(find.text('Verify your sign-in'), findsNothing);
    expect(auth.didCall('requestLoginOtp'), isFalse);
  });

  testWidgets(
    'password recovery preserves selected organization and back navigation keeps it on login',
    (WidgetTester tester) async {
      final auth = FakeAuthService();
      final orgContext = _seededOrgController(selected: _sampleOrgs.last);
      addTearDown(orgContext.dispose);

      await tester.pumpWidget(
        authTestApp(
          authService: auth,
          flavor: AppFlavor.user,
          initialRoute: UserRoutes.login,
          organizationContext: orgContext,
        ),
      );
      await pumpAuthFrame(tester);

      await tapAuthNavigation(tester, find.text('Forgot password?'));
      expect(find.text('Reset your password'), findsOneWidget);
      expect(find.text('Beta Wealth'), findsOneWidget);

      await enterField(tester, 0, 'user@example.com');
      await tapAuth(tester, find.text('Send reset code'));
      expect(
        auth.call('requestPasswordReset')?.values['email'],
        'user@example.com',
      );
      expect(find.text('Reset password'), findsOneWidget);

      await enterField(tester, 1, '135790');
      await enterField(tester, 2, 'NewStrongPass1');
      await enterField(tester, 3, 'NewStrongPass1');
      await tapAuth(tester, find.text('Reset password'));

      expect(auth.call('confirmPasswordReset')?.values, <String, Object?>{
        'email': 'user@example.com',
        'otp': '135790',
        'newPassword': 'NewStrongPass1',
      });
      expect(
        find.text('Password updated. Sign in with your new password.'),
        findsOneWidget,
      );
      expect(find.text('Portfolio Overview'), findsNothing);

      // Navigate back to login and confirm Beta Wealth is still selected
      await tester.pump(const Duration(seconds: 1));
      await tester.pumpAndSettle();
      expect(find.text('Sign in to your account'), findsOneWidget);
      expect(orgContext.selectedOrganization?.slug, 'beta-wealth');
      expect(find.text('Beta Wealth'), findsOneWidget);
    },
  );

  testWidgets(
    'backend authentication failures stay inline and never open home',
    (WidgetTester tester) async {
      final auth = FakeAuthService(
        failures: <String, Object>{'login': authFailure('INVALID_CREDENTIALS')},
      );
      final orgContext = _seededOrgController(selected: _sampleOrgs.first);
      addTearDown(orgContext.dispose);

      await tester.pumpWidget(
        authTestApp(
          authService: auth,
          flavor: AppFlavor.user,
          initialRoute: UserRoutes.login,
          organizationContext: orgContext,
        ),
      );
      await pumpAuthFrame(tester);

      await enterField(tester, 0, 'user@example.com');
      await enterField(tester, 1, 'wrong-password');
      await tapAuth(tester, find.text('Sign in'));

      expect(find.text('The email or password is incorrect.'), findsOneWidget);
      expect(find.text('Portfolio Overview'), findsNothing);
      expect(auth.didCall('login'), isTrue);
    },
  );

  testWidgets(
    'an authenticated user opening the login route sees protected home',
    (WidgetTester tester) async {
      final auth = FakeAuthService(
        initialSession: FakeAuthService.authenticatedSession(),
      );

      await tester.pumpWidget(
        authTestApp(
          authService: auth,
          flavor: AppFlavor.user,
          initialRoute: UserRoutes.login,
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Portfolio Overview'), findsOneWidget);
      expect(find.text('Sign in to your account'), findsNothing);
    },
  );

  testWidgets(
    'restored credentials show restoring state until the profile promotes the session',
    (WidgetTester tester) async {
      final auth = FakeAuthService(
        initialSession: const AuthSession.restoring(
          accessToken: 'stored-access',
          refreshToken: 'stored-refresh',
        ),
      );

      await tester.pumpWidget(
        authTestApp(
          authService: auth,
          flavor: AppFlavor.user,
          initialRoute: UserRoutes.login,
        ),
      );
      await pumpAuthFrame(tester);

      expect(find.text('Restoring your session'), findsOneWidget);
      expect(find.text('Portfolio Overview'), findsNothing);

      auth.updateSession(FakeAuthService.authenticatedSession());
      await tester.pumpAndSettle();

      expect(find.text('Portfolio Overview'), findsOneWidget);
      expect(find.text('Restoring your session'), findsNothing);
    },
  );

  testWidgets(
    'RestoringSessionScreen surfaces Retry and Sign In Again when session check fails',
    (WidgetTester tester) async {
      var retryCount = 0;
      var signOutCount = 0;

      await tester.pumpWidget(
        MaterialApp(
          home: RestoringSessionScreen(
            isRetrying: false,
            errorMessage: 'Unable to reach the WiseInvestor server.',
            onRetry: () => retryCount += 1,
            onSignOut: () => signOutCount += 1,
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Session check timed out'), findsOneWidget);
      expect(find.text('Server unreachable'), findsOneWidget);
      expect(find.text('Retry'), findsOneWidget);
      expect(find.text('Sign In Again'), findsOneWidget);

      await tester.tap(find.text('Retry'));
      await tester.tap(find.text('Sign In Again'));
      expect(retryCount, 1);
      expect(signOutCount, 1);
    },
  );
}
