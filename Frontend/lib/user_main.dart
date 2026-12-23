import 'package:material_ui/material_ui.dart';
import 'package:flutter_web_plugins/url_strategy.dart';

import 'apps/user/app/user_app.dart';
import 'core/config/app_environment.dart';
import 'core/services/app_bootstrap.dart';
import 'shared/utilities/app_logger.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  usePathUrlStrategy();
  final bootstrap = AppBootstrap.initialize(flavor: AppFlavor.user);
  AppLogger.info(
    'Starting User App (${bootstrap.config.environment.name})',
    enabled: bootstrap.config.enableLogging,
  );
  runApp(UserApp(bootstrap: bootstrap));
}
