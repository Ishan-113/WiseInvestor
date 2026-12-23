import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:wise_investor/apps/user/account/data/broker_repository.dart';
import 'package:wise_investor/apps/user/account/screens/account_workspace.dart';
import 'package:wise_investor/apps/user/account/widgets/broker_connections_section.dart';
import 'package:wise_investor/apps/user/account/widgets/profile_section.dart';
import 'package:wise_investor/apps/user/app/user_app.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/apps/user/dashboard/widgets/dashboard_header.dart';
import 'package:wise_investor/apps/user/screens/user_home_screen.dart';
import 'package:wise_investor/core/authentication/auth_api_service.dart';
import 'package:wise_investor/core/authentication/auth_service.dart';
import 'package:wise_investor/core/authentication/auth_session.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/network/api_client.dart';
import 'package:wise_investor/core/services/app_bootstrap.dart';
import 'package:wise_investor/core/storage/secure_storage_service.dart';
import 'package:wise_investor/shared/themes/theme_controller.dart';
import 'package:wise_investor/shared/themes/theme_scope.dart';
import 'package:wise_investor/user_dashboard_preview_main.dart';

import '../support/authenticated_bootstrap.dart';
import '../support/fake_auth_service.dart';

class _ForbiddenHttpOverrides extends HttpOverrides {
  @override
  HttpClient createHttpClient(SecurityContext? context) {
    throw StateError('UI-only account features must not make HTTP calls.');
  }
}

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

AppBootstrap _mockBackendBootstrap({
  required Future<http.Response> Function(http.BaseRequest request) handler,
}) {
  final config = AppConfig.fromEnvironment(flavor: AppFlavor.user);
  final storage = SecureStorageService(
    initialValues: <String, String>{
      'wise_investor_access_token': 'secret-access-token-value',
      'wise_investor_refresh_token': 'secret-refresh-token-value',
    },
  );
  final authService = AuthService(secureStorage: storage);
  authService.updateSession(
    const AuthSession(
      status: AuthStatus.authenticated,
      accessToken: 'secret-access-token-value',
      refreshToken: 'secret-refresh-token-value',
      role: 'USER',
      roles: <String>['USER'],
      user: <String, dynamic>{
        'id': 42,
        'first_name': 'Aarav',
        'last_name': 'Mehta',
        'email': 'aarav.mehta@example.com',
        'mobile': '+919876543210',
        'is_verified': true,
        'is_active': true,
        'roles': <String>['USER'],
      },
    ),
  );
  final apiClient = ApiClient(
    config: config,
    authService: authService,
    client: _MockHttpClient(handler),
  );
  final authApiService = AuthApiService(apiClient: apiClient);
  authService.setAuthApiService(authApiService);

  return AppBootstrap(
    config: config,
    authService: authService,
    apiClient: apiClient,
    secureStorage: storage,
    authApiService: authApiService,
  );
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('UserDisplayProfile & ProfileSection', () {
    test(
      'extracts non-invented mobile, verification, and roles from session',
      () {
        final full = UserDisplayProfile.fromSession(
          const AuthSession(
            status: AuthStatus.authenticated,
            accessToken: 'a',
            refreshToken: 'r',
            user: <String, dynamic>{
              'first_name': 'Priya',
              'last_name': 'Nair',
              'email': 'priya@example.com',
              'mobile': '+919812345678',
              'is_verified': true,
              'is_active': true,
              'roles': <String>['USER'],
            },
          ),
        );
        expect(full.displayName, 'Priya Nair');
        expect(full.initials, 'PN');
        expect(full.email, 'priya@example.com');
        expect(full.mobile, '+919812345678');
        expect(full.isVerified, isTrue);
        expect(full.roles, <String>['USER']);

        final minimal = UserDisplayProfile.fromSession(
          const AuthSession(
            status: AuthStatus.authenticated,
            accessToken: 'a',
            refreshToken: 'r',
            user: <String, dynamic>{'email': 'minimal@example.com'},
          ),
        );
        expect(minimal.displayName, isNull);
        expect(minimal.mobile, isNull);
        expect(minimal.isVerified, isNull);
        expect(minimal.roles, isEmpty);
      },
    );

    testWidgets(
      'displays available fields honestly without claiming verification when missing',
      (WidgetTester tester) async {
        final brokerRepo = MockBrokerRepository();
        addTearDown(brokerRepo.dispose);

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: Scaffold(
              body: SingleChildScrollView(
                child: AccountWorkspace(
                  profile: const UserDisplayProfile(
                    displayName: 'Guest Investor',
                    email: 'guest@example.com',
                    initials: 'GI',
                  ),
                  environmentLabel: 'development',
                  brokerRepository: brokerRepo,
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('Guest Investor'), findsWidgets);
        expect(find.text('g***@e***.com'), findsWidgets);
        expect(find.text('guest@example.com'), findsNothing);
        expect(find.text('Not provided'), findsOneWidget);
        expect(find.text('Verification Unavailable'), findsOneWidget);
        expect(find.text('Unavailable in current session'), findsOneWidget);
        expect(find.text('Verified'), findsNothing);
        expect(find.text('Help & Support'), findsNothing);
      },
    );

    testWidgets(
      'validates edits, supports cancel, saves local-only draft, and resets without network calls',
      (WidgetTester tester) async {
        final auth = FakeAuthService(
          initialSession: FakeAuthService.authenticatedSession(),
        );

        await HttpOverrides.runZoned(() async {
          await tester.pumpWidget(
            MaterialApp(
              theme: UserTheme.light,
              home: UserHomeScreen(
                environmentLabel: 'development',
                authService: auth,
                clock: () => DateTime(2026, 12, 1, 10, 0),
              ),
            ),
          );
          await tester.pumpAndSettle();

          await tester.tap(find.byTooltip('Account menu'));
          await tester.pumpAndSettle();
          await tester.tap(find.text('Account Settings'));
          await tester.pumpAndSettle();

          expect(find.text('Investor Profile'), findsOneWidget);
          expect(find.text('Verified'), findsWidgets);

          // Open edit form
          await tester.ensureVisible(find.text('Edit Profile'));
          await tester.tap(find.text('Edit Profile'));
          await tester.pumpAndSettle();

          expect(find.text('Local profile draft'), findsOneWidget);

          // Invalid empty display name + invalid mobile
          final displayNameField = find.byWidgetPredicate(
            (w) =>
                w is TextField &&
                w.decoration?.hintText == 'Enter your display name',
          );
          final mobileField = find.byWidgetPredicate(
            (w) =>
                w is TextField &&
                w.decoration?.hintText == 'Optional, e.g. +919876543210',
          );

          await tester.enterText(displayNameField, '   ');
          await tester.enterText(mobileField, '123');
          await tester.ensureVisible(find.text('Save Local Draft'));
          await tester.tap(find.text('Save Local Draft'));
          await tester.pumpAndSettle();

          expect(find.text('Display name is required.'), findsOneWidget);
          expect(
            find.text('Use 7-15 digits with an optional leading +.'),
            findsOneWidget,
          );
          expect(find.text('Profile Edit Issue'), findsOneWidget);

          // Cancel discards changes and restores Test User
          await tester.ensureVisible(find.text('Cancel'));
          await tester.tap(find.text('Cancel'));
          await tester.pumpAndSettle();

          expect(find.text('Save Local Draft'), findsNothing);
          expect(find.text('Test User'), findsWidgets);

          // Re-open edit form, enter valid draft, and save locally
          await tester.ensureVisible(find.text('Edit Profile'));
          await tester.tap(find.text('Edit Profile'));
          await tester.pumpAndSettle();

          await tester.enterText(displayNameField, 'Rohan Verma');
          await tester.enterText(mobileField, '+919876501234');
          await tester.ensureVisible(find.text('Save Local Draft'));
          await tester.tap(find.text('Save Local Draft'));
          await tester.pumpAndSettle();

          expect(find.text('Local Draft Updated'), findsOneWidget);
          expect(find.text('Unsaved draft'), findsOneWidget);
          expect(find.text('Local-Only Draft Active'), findsOneWidget);
          expect(
            find.textContaining('not been saved to your account'),
            findsOneWidget,
          );
          expect(find.text('Rohan Verma'), findsWidgets);
          expect(find.text('****1234'), findsOneWidget);
          expect(find.text('+919876501234'), findsNothing);

          // Survives switching to Dashboard and back to Account
          await tester.tap(find.text('Dashboard'));
          await tester.pumpAndSettle();
          expect(find.text('Portfolio Overview'), findsOneWidget);

          await tester.tap(find.byTooltip('Account menu'));
          await tester.pumpAndSettle();
          await tester.tap(find.text('Account Settings'));
          await tester.pumpAndSettle();
          expect(find.text('Unsaved draft'), findsOneWidget);
          expect(find.text('Rohan Verma'), findsWidgets);

          // Reset reverts back to session profile
          await tester.ensureVisible(find.text('Reset Local Draft'));
          await tester.tap(find.text('Reset Local Draft'));
          await tester.pumpAndSettle();
          expect(find.text('Unsaved draft'), findsNothing);
          await tester.tap(find.text('Dashboard'));
          await tester.pumpAndSettle();
          expect(find.text('Portfolio Overview'), findsOneWidget);
          expect(auth.calls, isEmpty);
        }, createHttpClient: _ForbiddenHttpOverrides().createHttpClient);
      },
    );

    testWidgets(
      'displays loading and error states when local draft save handler fails',
      (WidgetTester tester) async {
        final completer = Completer<void>();

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: Scaffold(
              body: SingleChildScrollView(
                child: ProfileSection(
                  profile: const UserDisplayProfile(
                    displayName: 'Test User',
                    email: 'test@example.com',
                    initials: 'TU',
                  ),
                  onSaveLocalDraft: (_) => completer.future,
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        await tester.ensureVisible(find.text('Edit Profile'));
        await tester.tap(find.text('Edit Profile'));
        await tester.pumpAndSettle();

        await tester.ensureVisible(find.text('Save Local Draft'));
        await tester.tap(find.text('Save Local Draft'));
        await tester.pump();
        expect(find.byType(CircularProgressIndicator), findsOneWidget);

        completer.completeError(StateError('Simulated local draft failure.'));
        await tester.pumpAndSettle();

        expect(find.text('Profile Edit Issue'), findsOneWidget);
        expect(find.text('Simulated local draft failure.'), findsOneWidget);
      },
    );
  });

  group('Theme Switching & Persistence in AccountWorkspace', () {
    testWidgets(
      'switches System, Light, Dark immediately and persists via SharedPreferences without network calls',
      (WidgetTester tester) async {
        SharedPreferences.setMockInitialValues(<String, Object>{});
        ThemeController? createdController;

        await HttpOverrides.runZoned(() async {
          await tester.pumpWidget(
            UserApp(
              bootstrap: authenticatedBootstrap(AppFlavor.user),
              onThemeControllerCreated: (c) => createdController = c,
            ),
          );
          await tester.pumpAndSettle();

          expect(createdController?.themeMode, ThemeMode.dark);
          await tester.tap(find.byTooltip('Account menu'));
          await tester.pumpAndSettle();
          await tester.tap(find.text('Account Settings'));
          await tester.pumpAndSettle();

          expect(find.text('Preferences & Appearance'), findsOneWidget);

          // Switch to Light
          await tester.ensureVisible(find.text('Light'));
          await tester.tap(find.text('Light').last);
          await tester.pumpAndSettle();

          var materialApp = tester.widget<MaterialApp>(
            find.byType(MaterialApp),
          );
          expect(materialApp.themeMode, ThemeMode.light);
          expect(
            Theme.of(tester.element(find.text('Preferences & Appearance')))
                .brightness,
            Brightness.light,
          );
          var prefs = await SharedPreferences.getInstance();
          expect(prefs.getString(ThemeController.preferenceKey), 'light');

          // Switch to Dark
          await tester.ensureVisible(find.text('Dark'));
          await tester.tap(find.text('Dark').last);
          await tester.pumpAndSettle();

          materialApp = tester.widget<MaterialApp>(find.byType(MaterialApp));
          expect(materialApp.themeMode, ThemeMode.dark);
          expect(
            Theme.of(tester.element(find.text('Preferences & Appearance')))
                .brightness,
            Brightness.dark,
          );
          prefs = await SharedPreferences.getInstance();
          expect(prefs.getString(ThemeController.preferenceKey), 'dark');

          // Switch back to System
          await tester.ensureVisible(find.text('System'));
          await tester.tap(find.text('System').last);
          await tester.pumpAndSettle();

          materialApp = tester.widget<MaterialApp>(find.byType(MaterialApp));
          expect(materialApp.themeMode, ThemeMode.system);
          prefs = await SharedPreferences.getInstance();
          expect(prefs.getString(ThemeController.preferenceKey), 'system');
        }, createHttpClient: _ForbiddenHttpOverrides().createHttpClient);

        // Verify fresh ThemeController restores persisted value ('system' here, or 'dark' when set)
        SharedPreferences.setMockInitialValues(<String, Object>{
          ThemeController.preferenceKey: 'dark',
        });
        final restored = await ThemeController.create();
        addTearDown(restored.dispose);
        expect(restored.themeMode, ThemeMode.dark);
      },
    );
  });

  group(
    'Security & Session UI, Sign-Out Confirmation, and Change Password',
    () {
      testWidgets(
        'never exposes tokens and requires confirmation before calling authService.logout',
        (WidgetTester tester) async {
          SharedPreferences.setMockInitialValues(<String, Object>{});
          final auth = FakeAuthService(
            initialSession: FakeAuthService.authenticatedSession(),
            restoreOutcome: FakeRestoreOutcome.authenticated,
          );

          await tester.pumpWidget(
            UserApp(bootstrap: bootstrapWithAuthService(AppFlavor.user, auth)),
          );
          await tester.pumpAndSettle();

          await tester.tap(find.byTooltip('Account menu'));
          await tester.pumpAndSettle();
          await tester.tap(find.text('Account Settings'));
          await tester.pumpAndSettle();

          expect(find.text('Security & Session'), findsOneWidget);
          expect(find.text('Authenticated'), findsWidgets);
          expect(
            find.text('Stored in secure device storage (hidden)'),
            findsOneWidget,
          );
          // Never expose access or refresh tokens
          expect(find.textContaining('access-token'), findsNothing);
          expect(find.textContaining('refresh-token'), findsNothing);

          // Tap Sign Out -> Cancel keeps session active
          await tester.ensureVisible(find.text('Sign Out of Account'));
          await tester.tap(find.text('Sign Out of Account'));
          await tester.pumpAndSettle();

          expect(find.text('Sign Out of WiseInvestor'), findsOneWidget);
          await tester.tap(find.text('Cancel'));
          await tester.pumpAndSettle();
          expect(auth.didCall('logout'), isFalse);
          expect(find.text('Security & Session'), findsOneWidget);

          // Confirm Sign Out -> logs out and returns to login screen
          await tester.ensureVisible(find.text('Sign Out of Account'));
          await tester.tap(find.text('Sign Out of Account'));
          await tester.pumpAndSettle();
          await tester.tap(find.text('Confirm Sign Out'));
          await tester.pumpAndSettle();

          expect(auth.didCall('logout'), isTrue);
          // Since 4493dca, clearing the session routes to the public landing.
          // The explicit Sign in action still opens the normal authentication form.
          expect(find.text('Sign in'), findsOneWidget);
          await tester.ensureVisible(find.text('Sign in'));
          await tester.tap(find.text('Sign in'));
          await tester.pumpAndSettle();
          expect(find.text('Sign in to your account'), findsOneWidget);
        },
      );

      testWidgets(
        'shows honest unavailable state when Change Password is opened without backend auth API',
        (WidgetTester tester) async {
          final auth = FakeAuthService(
            initialSession: FakeAuthService.authenticatedSession(),
          );

          await tester.pumpWidget(
            MaterialApp(
              theme: UserTheme.light,
              home: UserHomeScreen(
                environmentLabel: 'development',
                authService: auth,
              ),
            ),
          );
          await tester.pumpAndSettle();

          await tester.tap(find.byTooltip('Account menu'));
          await tester.pumpAndSettle();
          await tester.tap(find.text('Account Settings'));
          await tester.pumpAndSettle();

          await tester.ensureVisible(find.text('Change Password'));
          await tester.tap(find.text('Change Password'));
          await tester.pumpAndSettle();

          expect(find.text('Change password'), findsOneWidget);
          expect(
            find.text('Backend Authentication Unavailable'),
            findsOneWidget,
          );
          expect(find.text('Update Password'), findsNothing);

          await tester.tap(find.text('Return to Account'));
          await tester.pumpAndSettle();
          expect(find.text('Security & Session'), findsOneWidget);
        },
      );

      testWidgets(
        'Change Password handles unreachable backend honestly without clearing session, and succeeds when backend confirms',
        (WidgetTester tester) async {
          SharedPreferences.setMockInitialValues(<String, Object>{});
          var shouldSucceed = false;
          var changePasswordCalls = 0;

          final bootstrap = _mockBackendBootstrap(
            handler: (request) async {
              if (request.url.path.endsWith('/auth/me/')) {
                return http.Response(
                  jsonEncode(<String, dynamic>{
                    'id': 42,
                    'first_name': 'Aarav',
                    'last_name': 'Mehta',
                    'email': 'aarav.mehta@example.com',
                    'mobile': '+919876543210',
                    'is_verified': true,
                    'is_active': true,
                    'roles': <String>['USER'],
                  }),
                  200,
                );
              }
              if (request.url.path.endsWith('/auth/change-password/')) {
                changePasswordCalls++;
                if (!shouldSucceed) {
                  return http.Response(
                    jsonEncode(<String, dynamic>{
                      'error': <String, dynamic>{
                        'code': 'INTERNAL_SERVER_ERROR',
                        'message': 'Service unavailable',
                      },
                    }),
                    503,
                  );
                }
                return http.Response(
                  jsonEncode(<String, dynamic>{'detail': 'Password updated'}),
                  200,
                );
              }
              return http.Response('{}', 404);
            },
          );

          await tester.pumpWidget(
            UserApp(
              bootstrap: bootstrap,
              themeController: ThemeController(initialMode: ThemeMode.light),
            ),
          );
          await tester.pumpAndSettle();

          // Tokens must not be exposed
          expect(
            find.textContaining('secret-access-token-value'),
            findsNothing,
          );
          expect(
            find.textContaining('secret-refresh-token-value'),
            findsNothing,
          );

          await tester.tap(find.byTooltip('Account menu'));
          await tester.pumpAndSettle();
          await tester.tap(find.text('Account Settings'));
          await tester.pumpAndSettle();

          await tester.ensureVisible(find.text('Change Password'));
          await tester.tap(find.text('Change Password'));
          await tester.pumpAndSettle();

          expect(find.text('Update Password'), findsOneWidget);

          final currentField = find.byWidgetPredicate(
            (w) =>
                w is TextField &&
                w.decoration?.hintText == 'Enter current password',
          );
          final newField = find.byWidgetPredicate(
            (w) =>
                w is TextField &&
                w.decoration?.hintText == 'Enter new password',
          );
          final confirmField = find.byWidgetPredicate(
            (w) =>
                w is TextField &&
                w.decoration?.hintText == 'Re-enter new password',
          );

          await tester.enterText(currentField, 'OldPassword123!');
          await tester.enterText(newField, 'NewPassword123!');
          await tester.enterText(confirmField, 'NewPassword123!');

          // Backend unavailable -> honest error, session remains authenticated
          await tester.ensureVisible(find.text('Update Password'));
          await tester.tap(find.text('Update Password'));
          await tester.pumpAndSettle();

          expect(changePasswordCalls, 1);
          expect(find.text('Unable to Change Password'), findsOneWidget);
          expect(
            find.textContaining(
              'authentication backend is currently unavailable',
            ),
            findsOneWidget,
          );
          expect(bootstrap.authService.isAuthenticated, isTrue);

          // Backend succeeds -> calls changePassword and clears session back to login
          shouldSucceed = true;
          await tester.ensureVisible(find.text('Update Password'));
          await tester.tap(find.text('Update Password'));
          await tester.pumpAndSettle();

          expect(changePasswordCalls, 2);
          expect(bootstrap.authService.isAuthenticated, isFalse);
          // Since 4493dca, clearing the session routes to the public landing.
          // The explicit Sign in action still opens the normal authentication form.
          expect(find.text('Sign in'), findsOneWidget);
          await tester.ensureVisible(find.text('Sign in'));
          await tester.tap(find.text('Sign in'));
          await tester.pumpAndSettle();
          expect(find.text('Sign in to your account'), findsOneWidget);
        },
      );

      testWidgets(
        'Demo preview mode shows honest unauthenticated state without Sign Out button',
        (WidgetTester tester) async {
          SharedPreferences.setMockInitialValues(<String, Object>{});

          await tester.pumpWidget(
            UserDashboardPreviewApp(clock: () => DateTime(2026, 12, 1, 10, 0)),
          );
          await tester.pumpAndSettle();

          await tester.tap(find.byTooltip('Account menu'));
          await tester.pumpAndSettle();
          expect(find.text('Sign Out'), findsNothing);
          await tester.tap(find.text('Account Settings'));
          await tester.pumpAndSettle();

          expect(find.text('Preview Mode'), findsOneWidget);
          expect(find.text('Not signed in'), findsOneWidget);
          expect(find.text('Sign Out of Account'), findsNothing);
          expect(find.text('Sign Out'), findsNothing);
          expect(find.text('Sign out'), findsNothing);
        },
      );
    },
  );

  group('Broker Connections Integrity, Responsive Layouts, and Themes', () {
    testWidgets(
      'preserves BrokerConnectionsSection separately from WiseInvestor account settings',
      (WidgetTester tester) async {
        final brokerRepo = MockBrokerRepository(
          clock: () => DateTime(2026, 12, 1, 10, 0),
        );
        addTearDown(brokerRepo.dispose);

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: UserHomeScreen(
              environmentLabel: 'development',
              authService: FakeAuthService(
                initialSession: FakeAuthService.authenticatedSession(),
              ),
              brokerRepository: brokerRepo,
              clock: () => DateTime(2026, 12, 1, 10, 0),
            ),
          ),
        );
        await tester.pumpAndSettle();

        await tester.tap(find.byTooltip('Account menu'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Account Settings'));
        await tester.pumpAndSettle();

        expect(find.text('Account & Settings'), findsOneWidget);
        expect(find.text('Connected Brokers'), findsOneWidget);
        expect(find.byType(BrokerConnectionsSection), findsOneWidget);
        expect(find.text('No Broker Accounts Connected'), findsOneWidget);

        await tester.ensureVisible(find.text('Connect').first);
        await tester.tap(find.text('Connect').first);
        await tester.pumpAndSettle();
        await tester.ensureVisible(find.text('Connect simulated account'));
        await tester.tap(find.text('Connect simulated account'));
        await tester.pumpAndSettle();

        expect(find.text('Connected Broker Accounts (1)'), findsOneWidget);
        expect(find.text('1 Active Broker'), findsOneWidget);
      },
    );

    testWidgets(
      'renders AccountWorkspace cleanly across mobile, tablet, desktop and Light/Dark themes',
      (WidgetTester tester) async {
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        tester.view.devicePixelRatio = 1.0;

        final themeController = ThemeController(initialMode: ThemeMode.light);
        addTearDown(themeController.dispose);
        final brokerRepo = MockBrokerRepository();
        addTearDown(brokerRepo.dispose);
        final auth = FakeAuthService(
          initialSession: FakeAuthService.authenticatedSession(),
        );

        Widget buildTree() {
          return ThemeScope(
            controller: themeController,
            child: ListenableBuilder(
              listenable: themeController,
              builder: (context, _) => MaterialApp(
                theme: UserTheme.light,
                darkTheme: UserTheme.dark,
                themeMode: themeController.themeMode,
                home: UserHomeScreen(
                  environmentLabel: 'development',
                  authService: auth,
                  brokerRepository: brokerRepo,
                  clock: () => DateTime(2026, 12, 1, 10, 0),
                ),
              ),
            ),
          );
        }

        // Mobile (390x844) Light
        tester.view.physicalSize = const Size(390, 844);
        await tester.pumpWidget(buildTree());
        await tester.pumpAndSettle();
        // Account Settings is accessed via the top-right Account menu on mobile too
        await tester.tap(find.byTooltip('Account menu'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Account Settings'));
        await tester.pumpAndSettle();

        expect(find.text('Investor Profile'), findsOneWidget);
        expect(find.text('Preferences & Appearance'), findsOneWidget);
        expect(find.text('Security & Session'), findsOneWidget);
        expect(find.byType(BrokerConnectionsSection), findsOneWidget);
        expect(tester.takeException(), isNull);

        // Tablet (800x900) Dark
        await themeController.setThemeMode(ThemeMode.dark);
        tester.view.physicalSize = const Size(800, 900);
        await tester.pumpWidget(buildTree());
        await tester.pumpAndSettle();
        expect(
          Theme.of(tester.element(find.text('Investor Profile'))).brightness,
          Brightness.dark,
        );
        expect(tester.takeException(), isNull);

        // Desktop (1280x900) Light & Dark
        await themeController.setThemeMode(ThemeMode.light);
        tester.view.physicalSize = const Size(1280, 900);
        await tester.pumpWidget(buildTree());
        await tester.pumpAndSettle();
        expect(
          Theme.of(tester.element(find.text('Investor Profile'))).brightness,
          Brightness.light,
        );
        expect(tester.takeException(), isNull);
      },
    );
  });
}
