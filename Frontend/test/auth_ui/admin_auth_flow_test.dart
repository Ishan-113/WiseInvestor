import 'package:flutter_test/flutter_test.dart';
import 'package:wise_investor/apps/admin/navigation/admin_routes.dart';
import 'package:wise_investor/core/authentication/auth_session.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/shared/authentication/admin_authorization.dart';

import '../support/auth_ui_test_helpers.dart';
import '../support/fake_auth_service.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('AdminAuthorization backend role contract', () {
    test('requires an authenticated, verified, active ADMIN session', () {
      expect(
        AdminAuthorization.isAllowed(FakeAuthService.authenticatedSession()),
        isFalse,
      );
      expect(
        AdminAuthorization.isAllowed(
          FakeAuthService.authenticatedSession(
            roles: const <String>['RESEARCH_ANALYST'],
          ),
        ),
        isFalse,
      );
      expect(
        AdminAuthorization.isAllowed(
          FakeAuthService.authenticatedSession(roles: const <String>['ADMIN']),
        ),
        isTrue,
      );

      final unverified = AuthSession(
        status: AuthStatus.authenticated,
        accessToken: 'access-token',
        roles: const <String>['ADMIN'],
        user: <String, dynamic>{'is_verified': false, 'is_active': true},
      );
      expect(AdminAuthorization.isAllowed(unverified), isFalse);

      final inactive = AuthSession(
        status: AuthStatus.authenticated,
        accessToken: 'access-token',
        roles: const <String>['ADMIN'],
        user: <String, dynamic>{'is_verified': true, 'is_active': false},
      );
      expect(AdminAuthorization.isAllowed(inactive), isFalse);

      expect(
        AdminAuthorization.isAllowed(
          AuthSession.restoring(accessToken: 'a', refreshToken: 'r'),
        ),
        isFalse,
      );
    });
  });

  testWidgets(
    'unauthenticated Admin home shows login but no public registration',
    (WidgetTester tester) async {
      final auth = FakeAuthService();
      await tester.pumpWidget(
        authTestApp(
          authService: auth,
          flavor: AppFlavor.admin,
          initialRoute: AdminRoutes.home,
        ),
      );
      await pumpAuthFrame(tester);

      expect(find.text('Sign in to Admin'), findsOneWidget);
      expect(find.text('WiseInvestor Admin Application'), findsNothing);
      expect(find.text('Create an account'), findsNothing);
      expect(find.text('Sign in with OTP'), findsOneWidget);
    },
  );

  testWidgets(
    'admin login reaches protected home and logout returns to login',
    (WidgetTester tester) async {
      final auth = FakeAuthService(authenticatedRoles: const <String>['ADMIN']);
      await tester.pumpWidget(
        authTestApp(
          authService: auth,
          flavor: AppFlavor.admin,
          initialRoute: AdminRoutes.home,
        ),
      );
      await pumpAuthFrame(tester);

      await enterField(tester, 0, 'admin@example.com');
      await enterField(tester, 1, 'AdminPass123');
      await tapAuth(tester, find.text('Sign in'));

      expect(auth.call('login')?.values['email'], 'admin@example.com');
      expect(find.text('WiseInvestor Admin Application'), findsOneWidget);

      await tapAuth(tester, find.text('Sign out'));

      expect(auth.didCall('logout'), isTrue);
      expect(find.text('Sign in to Admin'), findsOneWidget);
    },
  );

  testWidgets('admin OTP login requests and verifies a backend code', (
    WidgetTester tester,
  ) async {
    final auth = FakeAuthService(authenticatedRoles: const <String>['ADMIN']);
    await tester.pumpWidget(
      authTestApp(
        authService: auth,
        flavor: AppFlavor.admin,
        initialRoute: AdminRoutes.home,
      ),
    );
    await pumpAuthFrame(tester);

    await tapAuthNavigation(tester, find.text('Sign in with OTP'));
    expect(find.text('Admin login code'), findsOneWidget);

    await enterField(tester, 0, 'admin@example.com');
    await tapAuth(tester, find.text('Send login code'));
    expect(auth.didCall('requestLoginOtp'), isTrue);

    await enterField(tester, 1, '987654');
    await tapAuthNavigation(tester, find.text('Verify and sign in'));

    expect(auth.call('verifyLoginOtp')?.values['otp'], '987654');
    expect(find.text('WiseInvestor Admin Application'), findsOneWidget);
  });

  testWidgets('admin password recovery uses backend reset endpoints', (
    WidgetTester tester,
  ) async {
    final auth = FakeAuthService();
    await tester.pumpWidget(
      authTestApp(
        authService: auth,
        flavor: AppFlavor.admin,
        initialRoute: AdminRoutes.home,
      ),
    );
    await pumpAuthFrame(tester);

    await tapAuthNavigation(tester, find.text('Forgot password?'));
    expect(find.text('Reset your Admin password'), findsOneWidget);

    await enterField(tester, 0, 'admin@example.com');
    await tapAuth(tester, find.text('Send reset code'));
    expect(auth.didCall('requestPasswordReset'), isTrue);

    await enterField(tester, 1, '111222');
    await enterField(tester, 2, 'AdminNewPass1');
    await enterField(tester, 3, 'AdminNewPass1');
    await tapAuth(tester, find.text('Reset password'));

    expect(auth.call('confirmPasswordReset')?.values['otp'], '111222');
    expect(
      find.text('Password updated. Sign in with your new password.'),
      findsOneWidget,
    );
  });

  testWidgets(
    'authenticated non-admin session is rejected before home renders',
    (WidgetTester tester) async {
      final auth = FakeAuthService(
        initialSession: FakeAuthService.authenticatedSession(),
      );
      await tester.pumpWidget(
        authTestApp(
          authService: auth,
          flavor: AppFlavor.admin,
          initialRoute: AdminRoutes.home,
        ),
      );
      await pumpAuthFrame(tester);

      expect(find.text('Admin access required'), findsOneWidget);
      expect(find.text('WiseInvestor Admin Application'), findsNothing);
      expect(find.text('Sign in to Admin'), findsNothing);

      await tapAuth(tester, find.text('Sign out'));

      expect(auth.didCall('clearSession'), isTrue);
      expect(find.text('Sign in to Admin'), findsOneWidget);
    },
  );

  testWidgets(
    'authenticated ADMIN opening login sees protected home, not login',
    (WidgetTester tester) async {
      final auth = FakeAuthService(
        initialSession: FakeAuthService.authenticatedSession(
          roles: const <String>['ADMIN'],
        ),
      );

      await tester.pumpWidget(
        authTestApp(
          authService: auth,
          flavor: AppFlavor.admin,
          initialRoute: AdminRoutes.login,
        ),
      );
      await pumpAuthFrame(tester);

      expect(find.text('WiseInvestor Admin Application'), findsOneWidget);
      expect(find.text('Sign in to Admin'), findsNothing);
    },
  );

  testWidgets('Admin registration route does not exist', (
    WidgetTester tester,
  ) async {
    final auth = FakeAuthService();
    await tester.pumpWidget(
      authTestApp(
        authService: auth,
        flavor: AppFlavor.admin,
        initialRoute: '/register',
      ),
    );
    await pumpAuthFrame(tester);

    expect(
      find.text('Route not found in Admin App: /register'),
      findsOneWidget,
    );
    expect(find.text('Register for WiseInvestor'), findsNothing);
  });

  testWidgets(
    'restoring Admin credentials wait for profile validation before home',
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
          flavor: AppFlavor.admin,
          initialRoute: AdminRoutes.home,
        ),
      );
      await pumpAuthFrame(tester);

      expect(find.text('Restoring your session'), findsOneWidget);
      expect(find.text('WiseInvestor Admin Application'), findsNothing);

      auth.updateSession(
        FakeAuthService.authenticatedSession(roles: const <String>['ADMIN']),
      );
      await pumpAuthFrame(tester);

      expect(find.text('WiseInvestor Admin Application'), findsOneWidget);
      expect(find.text('Restoring your session'), findsNothing);
    },
  );
}
