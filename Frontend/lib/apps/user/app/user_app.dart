import 'package:material_ui/material_ui.dart';

import '../../../core/config/app_environment.dart';
import '../../../core/services/app_bootstrap.dart';
import '../navigation/user_router.dart';
import '../navigation/user_routes.dart';
import 'user_theme.dart';

class UserApp extends StatelessWidget {
  UserApp({
    super.key,
    AppBootstrap? bootstrap,
  }) : bootstrap = bootstrap ??
            AppBootstrap.initialize(flavor: AppFlavor.user);

  final AppBootstrap bootstrap;

  @override
  Widget build(BuildContext context) {
    final router = UserRouter(config: bootstrap.config);

    return MaterialApp(
      title: bootstrap.config.appTitle,
      debugShowCheckedModeBanner: false,
      theme: UserTheme.light,
      darkTheme: UserTheme.dark,
      initialRoute: UserRoutes.home,
      onGenerateRoute: router.onGenerateRoute,
      onUnknownRoute: router.onUnknownRoute,
    );
  }
}
