import 'package:material_ui/material_ui.dart';

import '../../../../core/authentication/auth_service.dart';
import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../dashboard/widgets/dashboard_header.dart';
import '../screens/user_change_password_screen.dart';
import 'privacy_value.dart';

/// Account security, current session summary, password change entry point,
/// and confirmed sign-out controls.
///
/// Only renders session details actually present on [AuthService] and never
/// exposes access or refresh tokens.
class SecuritySection extends StatelessWidget {
  const SecuritySection({
    super.key,
    required this.profile,
    required this.environmentLabel,
    this.authService,
    this.onSignOut,
  });

  final UserDisplayProfile profile;
  final String environmentLabel;
  final AuthService? authService;
  final Future<void> Function()? onSignOut;

  void _openChangePassword(BuildContext context) {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => UserChangePasswordScreen(
          authService: authService,
          environmentLabel: environmentLabel,
        ),
      ),
    );
  }

  Future<void> _confirmSignOut(BuildContext context, AuthService auth) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) {
        final dialogWidth = (MediaQuery.sizeOf(dialogContext).width - 80).clamp(
          240.0,
          420.0,
        );
        return AlertDialog(
          title: const Text('Sign Out of WiseInvestor'),
          content: SizedBox(
            width: dialogWidth,
            child: const SingleChildScrollView(
              child: Text(
                'Sign out of your WiseInvestor account on this device? Any local-only profile draft edits in this session will be cleared.',
              ),
            ),
          ),
          actions: [
            AppButton(
              text: 'Cancel',
              variant: AppButtonVariant.outlined,
              onPressed: () => Navigator.of(dialogContext).pop(false),
            ),
            AppButton(
              text: 'Confirm Sign Out',
              onPressed: () => Navigator.of(dialogContext).pop(true),
            ),
          ],
        );
      },
    );

    if (confirmed == true) {
      await (onSignOut?.call() ?? auth.logout());
    }
  }

  @override
  Widget build(BuildContext context) {
    final auth = authService;
    if (auth == null) {
      return _buildContent(context, auth: null);
    }

    return ListenableBuilder(
      listenable: auth,
      builder: (context, _) => _buildContent(context, auth: auth),
    );
  }

  Widget _buildContent(BuildContext context, {required AuthService? auth}) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final isAuthenticated = auth != null && auth.isAuthenticated;
    final session = auth?.session;
    final sessionProfile = session != null
        ? UserDisplayProfile.fromSession(session)
        : profile;
    final signedInEmail = sessionProfile.email ?? profile.email;
    final roles = sessionProfile.roles.isNotEmpty
        ? sessionProfile.roles
        : profile.roles;

    return AppCard(
      header: AppSectionHeader(
        title: 'Security & Session',
        subtitle: 'Authentication status, password, and session sign-out',
        trailing: AppStatusBadge(
          label: isAuthenticated ? 'Authenticated' : 'Unauthenticated',
          variant: isAuthenticated
              ? AppStatusVariant.success
              : AppStatusVariant.neutral,
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          AppInfoRow(
            label: 'Session Status',
            value: isAuthenticated ? 'Authenticated' : 'Not signed in',
          ),
          if (isAuthenticated && signedInEmail != null) ...[
            const AppDivider(),
            AppInfoRow(
              label: 'Signed-in Account',
              value: '',
              valueWidget: PrivacyValue(
                value: signedInEmail,
                kind: PrivacyKind.email,
                label: 'signed-in email',
                alignment: TextAlign.end,
              ),
            ),
          ],
          if (isAuthenticated && roles.isNotEmpty) ...[
            const AppDivider(),
            AppInfoRow(label: 'Account Role', value: roles.join(', ')),
          ],
          const AppDivider(),
          AppInfoRow(
            label: 'Token Protection',
            value: isAuthenticated
                ? 'Stored in secure device storage (hidden)'
                : 'No session tokens stored',
          ),
          const SizedBox(height: AppSpacing.s8),
          Text(
            'Session expiry and active-device controls are not available.',
            style: theme.textTheme.labelSmall?.copyWith(
              color: palette.textMuted,
            ),
          ),
          const SizedBox(height: AppSpacing.s8),
          const AppDivider(),
          const SizedBox(height: AppSpacing.s8),
          _ActionRow(
            title: 'Password',
            subtitle: !isAuthenticated
                ? 'Sign in to change your password.'
                : (auth.hasAuthApi
                      ? 'Update your WiseInvestor account password.'
                      : 'Backend auth client is not connected in this session; opening shows deferred status.'),
            palette: palette,
            action: AppButton(
              text: 'Change Password',
              semanticsLabel: 'Change account password',
              variant: AppButtonVariant.outlined,
              size: AppButtonSize.small,
              icon: const Icon(Icons.lock_reset_outlined),
              enabled: isAuthenticated,
              onPressed: isAuthenticated
                  ? () => _openChangePassword(context)
                  : null,
            ),
          ),
          if (isAuthenticated) ...[
            const SizedBox(height: AppSpacing.s12),
            const AppDivider(),
            const SizedBox(height: AppSpacing.s12),
            _ActionRow(
              title: 'Sign Out',
              subtitle: 'Sign out of your WiseInvestor session on this device.',
              palette: palette,
              action: AppButton(
                text: 'Sign Out of Account',
                semanticsLabel: 'Sign out of WiseInvestor account',
                size: AppButtonSize.small,
                icon: const Icon(Icons.logout_rounded),
                onPressed: () => _confirmSignOut(context, auth),
              ),
            ),
          ],
        ],
      ),
    );
  }
}

class _ActionRow extends StatelessWidget {
  const _ActionRow({
    required this.title,
    required this.subtitle,
    required this.palette,
    required this.action,
  });

  final String title;
  final String subtitle;
  final AppColorPalette palette;
  final Widget action;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return LayoutBuilder(
      builder: (context, constraints) {
        final isCompact = constraints.maxWidth < 460;
        final textBlock = Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              title,
              style: theme.textTheme.titleSmall?.copyWith(
                color: palette.textPrimary,
                fontWeight: FontWeight.w600,
              ),
            ),
            const SizedBox(height: 2),
            Text(
              subtitle,
              style: theme.textTheme.bodySmall?.copyWith(
                color: palette.textSecondary,
              ),
            ),
          ],
        );

        if (isCompact) {
          return Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              textBlock,
              const SizedBox(height: AppSpacing.s8),
              action,
            ],
          );
        }

        return Row(
          crossAxisAlignment: CrossAxisAlignment.center,
          children: [
            Expanded(child: textBlock),
            const SizedBox(width: AppSpacing.s12),
            action,
          ],
        );
      },
    );
  }
}
