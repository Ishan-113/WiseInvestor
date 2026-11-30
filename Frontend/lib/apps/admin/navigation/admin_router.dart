import 'package:material_ui/material_ui.dart';

import '../../../core/authentication/auth_service.dart';
import '../../../core/config/app_environment.dart';
import '../../../shared/authentication/authentication.dart';
import '../screens/auth/admin_login_otp_screen.dart';
import '../screens/auth/admin_login_screen.dart';
import '../screens/auth/admin_password_recovery_screen.dart';
import '../screens/admin_home_screen.dart';
import 'admin_routes.dart';

class AdminRouter {
  AdminRouter({required this.config, AuthService? authService})
    : authService = authService ?? AuthService();

  final AppConfig config;
  final AuthService authService;

  Route<dynamic> onGenerateRoute(RouteSettings settings) {
    final environmentLabel = config.environment.name;

    Widget buildLogin(BuildContext _) => AdminLoginScreen(
      authService: authService,
      environmentLabel: environmentLabel,
    );

    return switch (settings.name) {
      AdminRoutes.home ||
      AdminRoutes.login ||
      AdminRoutes.unauthorized => _gatedRoute(settings, buildLogin),
      AdminRoutes.loginOtp => _gatedRoute(
        settings,
        (_) => AdminLoginOtpScreen(
          authService: authService,
          environmentLabel: environmentLabel,
          initialEmail: emailFrom(settings.arguments) ?? '',
        ),
      ),
      AdminRoutes.passwordRecovery => _gatedRoute(
        settings,
        (_) => AdminPasswordRecoveryScreen(
          authService: authService,
          environmentLabel: environmentLabel,
          initialEmail: emailFrom(settings.arguments) ?? '',
        ),
      ),
      _ => onUnknownRoute(settings),
    };
  }

  Route<dynamic> _gatedRoute(
    RouteSettings settings,
    WidgetBuilder unauthenticatedBuilder,
  ) {
    final environmentLabel = config.environment.name;
    return MaterialPageRoute<void>(
      settings: settings,
      builder: (_) => AuthGate(
        authService: authService,
        authorize: AdminAuthorization.isAllowed,
        builder: (_) => AdminHomeScreen(
          authService: authService,
          environmentLabel: environmentLabel,
        ),
        restoringBuilder: (_) => RestoringSessionScreen(
          appBarTitle: config.appTitle,
          eyebrow: 'Administrative access',
          environmentLabel: environmentLabel,
          icon: Icons.admin_panel_settings_outlined,
        ),
        unauthenticatedBuilder: unauthenticatedBuilder,
        unauthorizedBuilder: (_) => AuthUnauthorizedScreen(
          onSignOut: authService.clearSession,
          environmentLabel: environmentLabel,
        ),
      ),
    );
  }

  static String? emailFrom(Object? arguments) {
    if (arguments is String) return arguments;
    if (arguments is Map) return arguments['email']?.toString();
    return null;
  }

  Route<dynamic> onUnknownRoute(RouteSettings settings) {
    return MaterialPageRoute<void>(
      settings: settings,
      builder: (_) => Scaffold(
        appBar: AppBar(title: const Text('WiseInvestor Admin')),
        body: Center(
          child: Text('Route not found in Admin App: ${settings.name ?? ''}'),
        ),
      ),
    );
  }
}
