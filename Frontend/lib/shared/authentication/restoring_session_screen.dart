import 'package:material_ui/material_ui.dart';

import '../components/components.dart';
import '../themes/app_spacing.dart';
import 'auth_screen_scaffold.dart';

/// Visible state while stored credentials are being validated with the backend.
///
/// No user is presented as authenticated until profile validation succeeds.
class RestoringSessionScreen extends StatelessWidget {
  const RestoringSessionScreen({
    super.key,
    this.appBarTitle = 'WiseInvestor',
    this.eyebrow = 'Secure session',
    this.environmentLabel,
    this.icon = Icons.lock_outlined,
  });

  final String appBarTitle;
  final String eyebrow;
  final String? environmentLabel;
  final IconData icon;

  @override
  Widget build(BuildContext context) {
    return AuthScreenScaffold(
      appBarTitle: appBarTitle,
      eyebrow: eyebrow,
      headline: 'Restoring your session',
      description: 'Confirming your account with WiseInvestor. This usually takes only a moment.',
      environmentLabel: environmentLabel,
      icon: icon,
      child: const Padding(
        padding: EdgeInsets.symmetric(vertical: AppSpacing.s24),
        child: AppLoadingIndicator(message: 'Checking your saved session...'),
      ),
    );
  }
}
