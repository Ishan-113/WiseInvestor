import 'package:material_ui/material_ui.dart';

import '../../../shared/widgets/app_identity_scaffold.dart';

class UserHomeScreen extends StatelessWidget {
  const UserHomeScreen({
    super.key,
    required this.environmentLabel,
  });

  final String environmentLabel;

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
    );
  }
}
