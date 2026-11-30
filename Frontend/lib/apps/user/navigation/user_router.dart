import 'package:material_ui/material_ui.dart';

import '../../../core/config/app_environment.dart';
import '../screens/user_home_screen.dart';
import 'user_routes.dart';

class UserRouter {
  const UserRouter({required this.config});

  final AppConfig config;

  Route<dynamic> onGenerateRoute(RouteSettings settings) {
    return switch (settings.name) {
      UserRoutes.home => MaterialPageRoute<void>(
          settings: settings,
          builder: (_) => UserHomeScreen(
            environmentLabel: config.environment.name,
          ),
        ),
      _ => onUnknownRoute(settings),
    };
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
