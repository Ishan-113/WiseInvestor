import 'package:material_ui/material_ui.dart';

import '../../../core/config/app_environment.dart';
import '../../../core/services/app_bootstrap.dart';
import '../navigation/admin_router.dart';
import '../navigation/admin_routes.dart';
import 'admin_theme.dart';

class AdminApp extends StatelessWidget {
  AdminApp({
    super.key,
    AppBootstrap? bootstrap,
  }) : bootstrap = bootstrap ??
            AppBootstrap.initialize(flavor: AppFlavor.admin);

  final AppBootstrap bootstrap;

  @override
  Widget build(BuildContext context) {
    final router = AdminRouter(config: bootstrap.config);

    return MaterialApp(
      title: bootstrap.config.appTitle,
      debugShowCheckedModeBanner: false,
      theme: AdminTheme.light,
      darkTheme: AdminTheme.dark,
      initialRoute: AdminRoutes.home,
      onGenerateRoute: router.onGenerateRoute,
      onUnknownRoute: router.onUnknownRoute,
    );
  }
}
