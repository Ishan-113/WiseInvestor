import 'package:material_ui/material_ui.dart';

import '../../../shared/widgets/app_identity_scaffold.dart';

class AdminHomeScreen extends StatelessWidget {
  const AdminHomeScreen({
    super.key,
    required this.environmentLabel,
  });

  final String environmentLabel;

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
    );
  }
}
