import 'package:material_ui/material_ui.dart';

import '../components/components.dart';
import '../themes/app_spacing.dart';
import 'auth_screen_scaffold.dart';

/// Visible state while stored credentials are being validated with the backend.
///
/// No user is presented as authenticated until profile validation succeeds.
/// When the backend is temporarily unreachable, the screen exposes explicit
/// Retry and Sign In Again actions so the user is never trapped on a spinner.
class RestoringSessionScreen extends StatelessWidget {
  const RestoringSessionScreen({
    super.key,
    this.appBarTitle = 'Intuvane',
    this.eyebrow = 'Secure session',
    this.environmentLabel,
    this.icon = Icons.lock_outlined,
    this.isRetrying = true,
    this.showPlatformMark = true,
    this.errorMessage,
    this.onRetry,
    this.onSignOut,
  });

  final String appBarTitle;
  final String eyebrow;
  final String? environmentLabel;
  final IconData icon;
  final bool isRetrying;
  final bool showPlatformMark;
  final String? errorMessage;
  final VoidCallback? onRetry;
  final VoidCallback? onSignOut;

  @override
  Widget build(BuildContext context) {
    final showFailure =
        !isRetrying && errorMessage != null && errorMessage!.isNotEmpty;

    return AuthScreenScaffold(
      appBarTitle: appBarTitle,
      showPlatformMark: showPlatformMark,
      eyebrow: eyebrow,
      headline: showFailure
          ? 'Session check timed out'
          : 'Restoring your session',
      description: showFailure
          ? 'Your saved credentials are still stored locally, but we could not verify them right now.'
          : 'Confirming your account with Intuvane. This usually takes only a moment.',
      environmentLabel: environmentLabel,
      icon: icon,
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: AppSpacing.s16),
        child: showFailure
            ? Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                mainAxisSize: MainAxisSize.min,
                children: [
                  AppFeedbackBanner(
                    title: 'Server unreachable',
                    message: errorMessage!,
                    variant: AppFeedbackVariant.warning,
                  ),
                  const SizedBox(height: AppSpacing.s16),
                  Wrap(
                    spacing: AppSpacing.s12,
                    runSpacing: AppSpacing.s8,
                    alignment: WrapAlignment.end,
                    children: [
                      if (onSignOut != null)
                        AppButton(
                          text: 'Sign In Again',
                          variant: AppButtonVariant.outlined,
                          onPressed: onSignOut,
                        ),
                      if (onRetry != null)
                        AppButton(
                          text: 'Retry',
                          icon: const Icon(Icons.refresh_rounded),
                          onPressed: onRetry,
                        ),
                    ],
                  ),
                ],
              )
            : Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  const AppLoadingIndicator(
                    message: 'Checking your saved session...',
                  ),
                  if (onSignOut != null) ...[
                    const SizedBox(height: AppSpacing.s16),
                    AppButton(
                      text: 'Sign in with another account',
                      variant: AppButtonVariant.text,
                      size: AppButtonSize.small,
                      onPressed: onSignOut,
                    ),
                  ],
                ],
              ),
      ),
    );
  }
}
