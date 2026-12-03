import 'package:material_ui/material_ui.dart';

import '../../../core/authentication/auth_service.dart';
import '../../../core/config/app_environment.dart';
import '../../../core/network/api_client.dart';
import '../../../shared/authentication/authentication.dart';
import '../screens/auth/user_login_otp_screen.dart';
import '../screens/auth/user_login_screen.dart';
import '../screens/auth/user_password_recovery_screen.dart';
import '../screens/auth/user_registration_otp_screen.dart';
import '../screens/auth/user_registration_screen.dart';
import '../screens/user_home_screen.dart';
import '../shared/broker_onboarding_gate.dart';
import 'user_routes.dart';

class UserRouter {
  UserRouter({required this.config, AuthService? authService, this.apiClient})
    : authService = authService ?? AuthService();

  final AppConfig config;
  final AuthService authService;
  final ApiClient? apiClient;

  Route<dynamic> onGenerateRoute(RouteSettings settings) {
    final environmentLabel = config.environment.name;

    Widget buildLogin(BuildContext _) => UserLoginScreen(
      authService: authService,
      environmentLabel: environmentLabel,
    );

    return switch (settings.name) {
      UserRoutes.home || UserRoutes.login => _gatedRoute(settings, buildLogin),
      UserRoutes.register => _gatedRoute(
        settings,
        (_) => UserRegistrationScreen(
          authService: authService,
          environmentLabel: environmentLabel,
        ),
      ),
      UserRoutes.registerOtp => _gatedRoute(
        settings,
        (_) => UserRegistrationOtpScreen(
          authService: authService,
          environmentLabel: environmentLabel,
          email: emailFrom(settings.arguments) ?? '',
        ),
      ),
      UserRoutes.loginOtp => _gatedRoute(
        settings,
        (_) => UserLoginOtpScreen(
          authService: authService,
          environmentLabel: environmentLabel,
          initialEmail: emailFrom(settings.arguments) ?? '',
        ),
      ),
      UserRoutes.passwordRecovery => _gatedRoute(
        settings,
        (_) => UserPasswordRecoveryScreen(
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
        builder: (_) => BrokerOnboardingGate(
          authService: authService,
          environmentLabel: environmentLabel,
          apiClient: apiClient,
          builder: (_) => UserHomeScreen(
            authService: authService,
            environmentLabel: environmentLabel,
            apiClient: apiClient,
          ),
        ),
        restoringBuilder: (_) => RestoringSessionScreen(
          appBarTitle: config.appTitle,
          environmentLabel: environmentLabel,
          icon: Icons.trending_up_outlined,
        ),
        unauthenticatedBuilder: unauthenticatedBuilder,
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
        appBar: AppBar(title: const Text('WiseInvestor')),
        body: Center(
          child: Text('Route not found in User App: ${settings.name ?? ''}'),
        ),
      ),
    );
  }
}
