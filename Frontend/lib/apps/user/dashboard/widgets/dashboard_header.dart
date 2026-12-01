import 'package:material_ui/material_ui.dart';

import '../../../../core/authentication/auth_session.dart';
import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/theme_scope.dart';
import '../utils/inr_formatter.dart';

/// Resolved non-invented display profile extracted from [AuthSession.user].
@immutable
class UserDisplayProfile {
  const UserDisplayProfile({this.displayName, this.email, this.initials});

  final String? displayName;
  final String? email;
  final String? initials;

  factory UserDisplayProfile.fromSession(AuthSession? session) {
    final user = session?.user;
    if (user == null || user.isEmpty) {
      return const UserDisplayProfile();
    }

    final firstName = _nonEmptyString(user['first_name']);
    final lastName = _nonEmptyString(user['last_name']);
    final fullName =
        _nonEmptyString(user['full_name']) ?? _nonEmptyString(user['name']);
    final email = _nonEmptyString(user['email']);

    String? resolvedName;
    if (firstName != null && lastName != null) {
      resolvedName = '$firstName $lastName';
    } else if (firstName != null) {
      resolvedName = firstName;
    } else if (fullName != null) {
      resolvedName = fullName;
    }

    String? initials;
    if (firstName != null && lastName != null) {
      initials = '${firstName[0].toUpperCase()}${lastName[0].toUpperCase()}';
    } else if (resolvedName != null) {
      initials = resolvedName[0].toUpperCase();
    } else if (email != null) {
      initials = email[0].toUpperCase();
    }

    return UserDisplayProfile(
      displayName: resolvedName,
      email: email,
      initials: initials,
    );
  }

  String greetingPrefix(DateTime now) {
    final hour = now.hour;
    if (hour < 12) return 'Good morning';
    if (hour < 17) return 'Good afternoon';
    return 'Good evening';
  }

  String greetingHeadline(DateTime now) {
    final prefix = greetingPrefix(now);
    if (displayName != null) {
      return '$prefix, $displayName';
    }
    if (email != null) {
      return '$prefix, $email';
    }
    return prefix;
  }

  static String? _nonEmptyString(dynamic value) {
    if (value is! String) return null;
    final trimmed = value.trim();
    return trimmed.isEmpty ? null : trimmed;
  }
}

/// Top header of the User Dashboard displaying contextual greeting, current date,
/// user identity, and functional dashboard controls.
class DashboardHeader extends StatelessWidget {
  const DashboardHeader({
    super.key,
    this.session,
    this.profile,
    required this.now,
    required this.environmentLabel,
    required this.isRefreshing,
    required this.onRefresh,
  });

  final AuthSession? session;
  final UserDisplayProfile? profile;
  final DateTime now;
  final String environmentLabel;
  final bool isRefreshing;
  final VoidCallback onRefresh;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;
    final resolvedProfile = profile ?? UserDisplayProfile.fromSession(session);
    final themeController = ThemeScope.maybeOf(context);
    final dateText = InrFormatter.formatFullDate(now);

    final greeting = resolvedProfile.greetingHeadline(now);
    final subtitleParts = <String>[
      dateText,
      if (resolvedProfile.displayName != null && resolvedProfile.email != null)
        resolvedProfile.email!,
    ];

    final identityBadge = Container(
      padding: const EdgeInsets.symmetric(
        horizontal: AppSpacing.s12,
        vertical: AppSpacing.s4,
      ),
      decoration: BoxDecoration(
        color: palette.surface,
        borderRadius: AppRadius.mediumAll,
        border: Border.all(
          color: palette.border,
          width: AppBorderWidth.standard,
        ),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          CircleAvatar(
            radius: 13,
            backgroundColor: palette.interactiveContainer,
            foregroundColor: palette.onInteractiveContainer,
            child: resolvedProfile.initials != null
                ? Text(
                    resolvedProfile.initials!,
                    style: theme.textTheme.labelSmall?.copyWith(
                      color: palette.onInteractiveContainer,
                      fontWeight: FontWeight.w700,
                    ),
                  )
                : const Icon(Icons.person_outline_rounded, size: 16),
          ),
          const SizedBox(width: AppSpacing.s8),
          Text(
            resolvedProfile.displayName ??
                resolvedProfile.email ??
                'Investor Account',
            style: theme.textTheme.labelMedium?.copyWith(
              color: palette.textPrimary,
              fontWeight: FontWeight.w600,
            ),
          ),
        ],
      ),
    );

    final actionControls = Wrap(
      spacing: AppSpacing.s8,
      runSpacing: AppSpacing.s8,
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        const AppStatusBadge(
          label: 'Demo Data',
          variant: AppStatusVariant.info,
          icon: Icon(Icons.info_outline_rounded),
          semanticsLabel: 'Demonstration data mode active',
        ),
        identityBadge,
        if (themeController != null)
          AppIconButton(
            icon: Icon(
              isDark ? Icons.light_mode_outlined : Icons.dark_mode_outlined,
            ),
            variant: AppIconButtonVariant.outlined,
            size: AppButtonSize.small,
            tooltip: isDark ? 'Switch to light theme' : 'Switch to dark theme',
            semanticsLabel: isDark
                ? 'Switch to light theme'
                : 'Switch to dark theme',
            onPressed: () {
              themeController.setThemeMode(
                isDark ? ThemeMode.light : ThemeMode.dark,
              );
            },
          ),
        AppIconButton(
          icon: isRefreshing
              ? SizedBox(
                  width: 16,
                  height: 16,
                  child: CircularProgressIndicator(
                    strokeWidth: 2,
                    valueColor: AlwaysStoppedAnimation<Color>(
                      theme.colorScheme.primary,
                    ),
                  ),
                )
              : const Icon(Icons.refresh_rounded),
          variant: AppIconButtonVariant.outlined,
          size: AppButtonSize.small,
          tooltip: 'Refresh dashboard data',
          semanticsLabel: 'Refresh dashboard data',
          onPressed: isRefreshing ? null : onRefresh,
        ),
      ],
    );

    return AppCard(
      padding: const EdgeInsets.all(AppSpacing.s16),
      child: LayoutBuilder(
        builder: (context, constraints) {
          final isCompact = constraints.maxWidth < 680;
          final titleBlock = Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(
                'Investment Dashboard',
                style: theme.textTheme.labelMedium?.copyWith(
                  color: palette.interactiveLink,
                  fontWeight: FontWeight.w600,
                ),
              ),
              const SizedBox(height: AppSpacing.s4),
              Text(
                greeting,
                style: theme.textTheme.headlineSmall?.copyWith(
                  color: palette.textPrimary,
                  fontWeight: FontWeight.w600,
                ),
              ),
              const SizedBox(height: AppSpacing.s4),
              Text(
                subtitleParts.join(' • '),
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
                titleBlock,
                const SizedBox(height: AppSpacing.s12),
                actionControls,
              ],
            );
          }

          return Row(
            crossAxisAlignment: CrossAxisAlignment.center,
            children: [
              Expanded(child: titleBlock),
              const SizedBox(width: AppSpacing.s16),
              actionControls,
            ],
          );
        },
      ),
    );
  }
}
