import 'package:material_ui/material_ui.dart';

import '../../../shared/components/components.dart';
import '../../../shared/themes/app_spacing.dart';
import '../dashboard/widgets/user_dashboard_scaffold.dart';
import '../navigation/user_routes.dart';

/// The actual dashboard, rendered without an investor profile or live APIs.
class UserGuestPreviewScreen extends StatelessWidget {
  const UserGuestPreviewScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return UserDashboardScaffold.guest(
      appBarActions: const [
        Padding(
          padding: EdgeInsets.only(right: AppSpacing.s12),
          child: AppStatusBadge(
            label: 'Demo data',
            variant: AppStatusVariant.warning,
          ),
        ),
      ],
      topBanner: AppCard(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('Viewing the dashboard with demo data only.'),
            const SizedBox(height: AppSpacing.s8),
            Wrap(
              spacing: AppSpacing.s12,
              runSpacing: AppSpacing.s8,
              children: [
                OutlinedButton(
                  onPressed: () => Navigator.of(context)
                      .pushNamedAndRemoveUntil(UserRoutes.login, (_) => false),
                  child: const Text('Sign in'),
                ),
                TextButton(
                  onPressed: () =>
                      Navigator.of(context).pushNamed(UserRoutes.register),
                  child: const Text('Create account'),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
