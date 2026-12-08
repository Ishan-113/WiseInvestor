import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:wise_investor/apps/user/navigation/user_routes.dart';
import 'package:wise_investor/core/authentication/auth_session.dart';
import 'package:wise_investor/core/config/app_environment.dart';

import '../support/auth_ui_test_helpers.dart';
import '../support/fake_auth_service.dart';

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

      await tester.pumpWidget(
        authTestApp(
          authService: auth,
          flavor: AppFlavor.user,
          initialRoute: UserRoutes.home,
        ),
      );
      await pumpAuthFrame(tester);

      expect(find.text('Sign in to your account'), findsOneWidget);
      expect(find.text('Portfolio Overview'), findsNothing);
      expect(find.text('Sign in with OTP'), findsOneWidget);
      expect(find.text('Create an account'), findsOneWidget);
    },
  );

  testWidgets(
    'successful login reaches protected home and logout returns to login',
    (WidgetTester tester) async {
      // Clear pre-skipped so login flow tests onboarding first
      SharedPreferences.setMockInitialValues(<String, Object>{});

      final auth = FakeAuthService();
      await tester.pumpWidget(
        authTestApp(
          authService: auth,
          flavor: AppFlavor.user,
          initialRoute: UserRoutes.home,
        ),
      );
      await pumpAuthFrame(tester);

      await enterField(tester, 0, 'user@example.com');
      await enterField(tester, 1, 'Str0ngPass!');
      await tapAuth(tester, find.text('Sign in'));

      expect(auth.call('login')?.values['email'], 'user@example.com');
      expect(auth.call('login')?.values['password'], 'Str0ngPass!');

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
      expect(find.text('Sign in to your account'), findsOneWidget);
      expect(find.text('Portfolio Overview'), findsNothing);
    },
  );

  testWidgets(
    'registration submits backend fields, opens OTP, then authenticates',
    (WidgetTester tester) async {
      SharedPreferences.setMockInitialValues(<String, Object>{});

      final auth = FakeAuthService();
      await tester.pumpWidget(
        authTestApp(
          authService: auth,
          flavor: AppFlavor.user,
          initialRoute: UserRoutes.home,
        ),
      );
      await pumpAuthFrame(tester);

      await tapAuthNavigation(tester, find.text('Create an account'));
      expect(find.text('Register for WiseInvestor'), findsOneWidget);

      await enterField(tester, 0, 'Aarav');
      await enterField(tester, 1, 'Sharma');
      await enterField(tester, 2, 'aarav@example.com');
      await enterField(tester, 4, 'StrongPass1');
      await enterField(tester, 5, 'StrongPass1');
      await tapAuthNavigation(tester, find.text('Create account'));

      expect(auth.didCall('register'), isTrue);
      expect(auth.call('register')?.values['first_name'], isNull);
      expect(auth.call('register')?.values['firstName'], 'Aarav');
      expect(find.text('Confirm your email'), findsOneWidget);

      await enterField(tester, 0, '224466');
      await tapAuth(tester, find.text('Verify and sign in'));

      expect(auth.call('verifyOtp')?.values['purpose'], 'REGISTER_VERIFY');
      expect(auth.call('verifyOtp')?.values['otp'], '224466');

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

  testWidgets(
    'passwordless login requests a code and verifies it through AuthService',
    (WidgetTester tester) async {
      SharedPreferences.setMockInitialValues(<String, Object>{});

      final auth = FakeAuthService();
      await tester.pumpWidget(
        authTestApp(
          authService: auth,
          flavor: AppFlavor.user,
          initialRoute: UserRoutes.home,
        ),
      );
      await pumpAuthFrame(tester);

      await tapAuthNavigation(tester, find.text('Sign in with OTP'));
      expect(find.text('Sign in with a login code'), findsOneWidget);

      await enterField(tester, 0, 'user@example.com');
      await tapAuth(tester, find.text('Send login code'));
      expect(auth.didCall('requestLoginOtp'), isTrue);

      await enterField(tester, 1, '654321');
      await tapAuthNavigation(tester, find.text('Verify and sign in'));

      expect(auth.call('verifyLoginOtp')?.values['otp'], '654321');

      await tester.pumpAndSettle();
      expect(find.text('Optional Broker Onboarding'), findsOneWidget);
      await tapAuth(tester, find.text("I'll do this later").first);
      await tester.pumpAndSettle();

      expect(find.text('Portfolio Overview'), findsOneWidget);
    },
  );

  testWidgets(
    'password recovery completes both backend steps and returns success',
    (WidgetTester tester) async {
      final auth = FakeAuthService();
      await tester.pumpWidget(
        authTestApp(
          authService: auth,
          flavor: AppFlavor.user,
          initialRoute: UserRoutes.home,
        ),
      );
      await pumpAuthFrame(tester);

      await tapAuthNavigation(tester, find.text('Forgot password?'));
      expect(find.text('Reset your password'), findsOneWidget);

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
    },
  );

  testWidgets(
    'backend authentication failures stay inline and never open home',
    (WidgetTester tester) async {
      final auth = FakeAuthService(
        failures: <String, Object>{'login': authFailure('INVALID_CREDENTIALS')},
      );
      await tester.pumpWidget(
        authTestApp(
          authService: auth,
          flavor: AppFlavor.user,
          initialRoute: UserRoutes.home,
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
          initialRoute: UserRoutes.home,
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
}
