import 'package:material_ui/material_ui.dart';

import '../../../core/authentication/auth_service.dart';
import '../../../shared/widgets/app_identity_scaffold.dart';

class UserHomeScreen extends StatelessWidget {
  const UserHomeScreen({
    super.key,
    required this.environmentLabel,
    this.authService,
  });

  final String environmentLabel;
  final AuthService? authService;

  @override
  Widget build(BuildContext context) {
    return AppIdentityScaffold(
      appBarTitle: 'WiseInvestor',
      appLabel: 'User App',
      headline: 'WiseInvestor User Application',
      description:
          'Placeholder home screen for the WiseInvestor User App. '
          'Navigation and theme foundations are ready.',
      environmentLabel: environmentLabel,
      icon: Icons.trending_up,
      actions: authService == null
          ? null
          : <Widget>[
              Semantics(
                button: true,
                label: 'Sign out of the User app',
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
