import 'package:material_ui/material_ui.dart';

import 'apps/admin/app/admin_app.dart';
import 'core/config/app_environment.dart';
import 'core/services/app_bootstrap.dart';
import 'shared/utilities/app_logger.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  final bootstrap = AppBootstrap.initialize(flavor: AppFlavor.admin);
  AppLogger.info(
    'Starting Admin App (${bootstrap.config.environment.name})',
    enabled: bootstrap.config.enableLogging,
  );
  runApp(AdminApp(bootstrap: bootstrap));
}
