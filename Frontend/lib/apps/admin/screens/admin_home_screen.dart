import 'package:material_ui/material_ui.dart';

import '../../../core/authentication/auth_service.dart';
import '../../../shared/widgets/app_identity_scaffold.dart';

class AdminHomeScreen extends StatelessWidget {
  const AdminHomeScreen({
    super.key,
    required this.environmentLabel,
    this.authService,
  });

  final String environmentLabel;
  final AuthService? authService;

  @override
  Widget build(BuildContext context) {
    return AppIdentityScaffold(
      appBarTitle: 'WiseInvestor Admin',
      appLabel: 'Admin App',
      headline: 'WiseInvestor Admin Application',
      description:
          'Placeholder home screen for the WiseInvestor Admin App. '
          'Navigation and theme foundations are ready.',
      environmentLabel: environmentLabel,
      icon: Icons.admin_panel_settings_outlined,
      actions: authService == null
          ? null
          : <Widget>[
              Semantics(
                button: true,
                label: 'Sign out of the Admin app',
                child: TextButton.icon(
                  onPressed: () => authService!.logout(),
                  icon: const Icon(Icons.logout_outlined),
                  label: const Text('Sign out'),
                ),
              ),
            ],
    );
  }
}
