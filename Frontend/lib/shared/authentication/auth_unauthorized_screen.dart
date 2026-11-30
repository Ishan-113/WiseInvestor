import 'package:material_ui/material_ui.dart';

import '../components/components.dart';
import '../themes/app_spacing.dart';
import 'auth_screen_scaffold.dart';

/// Shown when a real authenticated session lacks the required admin access.
class AuthUnauthorizedScreen extends StatelessWidget {
  const AuthUnauthorizedScreen({
    super.key,
    required this.onSignOut,
    this.appBarTitle = 'WiseInvestor Admin',
    this.eyebrow = 'Access restricted',
    this.headline = 'Admin access required',
    this.message = 'This account does not have the administrative permissions required for the Admin app. Sign in with an account that has ADMIN access.',
    this.environmentLabel,
    this.icon = Icons.admin_panel_settings_outlined,
  });

  final Future<void> Function() onSignOut;
  final String appBarTitle;
  final String eyebrow;
  final String headline;
  final String message;
  final String? environmentLabel;
  final IconData icon;

  @override
  Widget build(BuildContext context) {
    return AuthScreenScaffold(
      appBarTitle: appBarTitle,
      eyebrow: eyebrow,
      headline: headline,
      description: 'Your account was verified, but it cannot open this area.',
      environmentLabel: environmentLabel,
      icon: icon,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          AppFeedbackBanner(
            message: message,
            variant: AppFeedbackVariant.warning,
          ),
          const SizedBox(height: AppSpacing.s24),
          AppButton(
            text: 'Sign out',
            semanticsLabel: 'Sign out of the Admin app',
            variant: AppButtonVariant.secondary,
            isFullWidth: true,
            onPressed: () => onSignOut(),
          ),
        ],
      ),
    );
  }
}
