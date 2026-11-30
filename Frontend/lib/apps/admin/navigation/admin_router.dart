import 'package:material_ui/material_ui.dart';

import '../../../core/config/app_environment.dart';
import '../screens/admin_home_screen.dart';
import 'admin_routes.dart';

class AdminRouter {
  const AdminRouter({required this.config});

  final AppConfig config;

  Route<dynamic> onGenerateRoute(RouteSettings settings) {
    return switch (settings.name) {
      AdminRoutes.home => MaterialPageRoute<void>(
          settings: settings,
          builder: (_) => AdminHomeScreen(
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
        appBar: AppBar(title: const Text('WiseInvestor Admin')),
        body: Center(
          child: Text('Route not found in Admin App: ${settings.name ?? ''}'),
        ),
      ),
    );
  }
}
