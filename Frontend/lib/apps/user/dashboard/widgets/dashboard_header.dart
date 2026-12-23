import 'package:flutter/foundation.dart' show listEquals;
import 'package:material_ui/material_ui.dart';

import '../../account/widgets/privacy_value.dart';

import '../../../../core/authentication/auth_session.dart';
import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_semantic_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/theme_scope.dart';
import '../utils/inr_formatter.dart';

/// Resolved non-invented display profile extracted from [AuthSession.user].
@immutable
class UserDisplayProfile {
  const UserDisplayProfile({
    this.displayName,
    this.email,
    this.initials,
    this.firstName,
    this.lastName,
    this.mobile,
    this.isVerified,
    this.isActive,
    this.roles = const <String>[],
  });

  final String? displayName;
  final String? email;
  final String? initials;
  final String? firstName;
  final String? lastName;
  final String? mobile;
  final bool? isVerified;
  final bool? isActive;
  final List<String> roles;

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
    final mobile = _nonEmptyString(user['mobile']);
    final isVerified = user['is_verified'] is bool
        ? user['is_verified'] as bool
        : null;
    final isActive = user['is_active'] is bool
        ? user['is_active'] as bool
        : null;
    final rawRoles = user['roles'] is List
        ? (user['roles'] as List)
              .map((role) => role.toString().trim())
              .where((role) => role.isNotEmpty)
              .toList(growable: false)
        : (session?.roles ?? const <String>[]);

    String? resolvedName;
    if (firstName != null && lastName != null) {
      resolvedName = '$firstName $lastName';
    } else if (firstName != null) {
      resolvedName = firstName;
    } else if (fullName != null) {
      resolvedName = fullName;
    }

    final initials = computeInitials(
      displayName: resolvedName,
      firstName: firstName,
      lastName: lastName,
      email: email,
    );

    return UserDisplayProfile(
      displayName: resolvedName,
      email: email,
      initials: initials,
      firstName: firstName,
      lastName: lastName,
      mobile: mobile,
      isVerified: isVerified,
      isActive: isActive,
      roles: List<String>.unmodifiable(rawRoles),
    );
  }

  static String? computeInitials({
    String? displayName,
    String? firstName,
    String? lastName,
    String? email,
  }) {
    final cleanFirst = _nonEmptyString(firstName);
    final cleanLast = _nonEmptyString(lastName);
    final cleanDisplay = _nonEmptyString(displayName);
    final cleanEmail = _nonEmptyString(email);

    if (cleanDisplay != null) {
      final parts = cleanDisplay
          .split(RegExp(r'\s+'))
          .where((p) => p.isNotEmpty)
          .toList(growable: false);
      if (parts.length >= 2) {
        return '${parts.first[0].toUpperCase()}${parts.last[0].toUpperCase()}';
      }
      return cleanDisplay[0].toUpperCase();
    }
    if (cleanFirst != null && cleanLast != null) {
      return '${cleanFirst[0].toUpperCase()}${cleanLast[0].toUpperCase()}';
    }
    if (cleanFirst != null) {
      return cleanFirst[0].toUpperCase();
    }
    if (cleanEmail != null) {
      return cleanEmail[0].toUpperCase();
    }
    return null;
  }

  UserDisplayProfile copyWith({
    String? displayName,
    bool clearDisplayName = false,
    String? email,
    String? initials,
    String? firstName,
    String? lastName,
    String? mobile,
    bool clearMobile = false,
    bool? isVerified,
    bool? isActive,
    List<String>? roles,
  }) {
    final nextDisplayName = clearDisplayName
        ? null
        : (displayName ?? this.displayName);
    final nextEmail = email ?? this.email;
    final nextMobile = clearMobile ? null : (mobile ?? this.mobile);
    final nextFirstName = firstName ?? this.firstName;
    final nextLastName = lastName ?? this.lastName;
    return UserDisplayProfile(
      displayName: nextDisplayName,
      email: nextEmail,
      initials:
          initials ??
          computeInitials(
            displayName: nextDisplayName,
            firstName: nextFirstName,
            lastName: nextLastName,
            email: nextEmail,
          ),
      firstName: nextFirstName,
      lastName: nextLastName,
      mobile: nextMobile,
      isVerified: isVerified ?? this.isVerified,
      isActive: isActive ?? this.isActive,
      roles: roles ?? this.roles,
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

  @override
  bool operator ==(Object other) {
    if (identical(this, other)) return true;
    return other is UserDisplayProfile &&
        other.displayName == displayName &&
        other.email == email &&
        other.initials == initials &&
        other.firstName == firstName &&
        other.lastName == lastName &&
        other.mobile == mobile &&
        other.isVerified == isVerified &&
        other.isActive == isActive &&
        listEquals(other.roles, roles);
  }

  @override
  int get hashCode => Object.hash(
    displayName,
    email,
    initials,
    firstName,
    lastName,
    mobile,
    isVerified,
    isActive,
    Object.hashAll(roles),
  );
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
    this.connectedBrokerCount,
    this.onOpenAccount,
  });

  final AuthSession? session;
  final UserDisplayProfile? profile;
  final DateTime now;
  final String environmentLabel;
  final bool isRefreshing;
  final VoidCallback onRefresh;
  final int? connectedBrokerCount;
  final VoidCallback? onOpenAccount;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;
    final resolvedProfile = profile ?? UserDisplayProfile.fromSession(session);
    final themeController = ThemeScope.maybeOf(context);
    final dateText = InrFormatter.formatFullDate(now);

    final greeting =
        resolvedProfile.displayName == null && resolvedProfile.email != null
        ? '${resolvedProfile.greetingPrefix(now)}, ${maskPrivateValue(resolvedProfile.email!, PrivacyKind.email)}'
        : resolvedProfile.greetingHeadline(now);
    final subtitleParts = <String>[
      dateText,
      if (resolvedProfile.displayName != null && resolvedProfile.email != null)
        maskPrivateValue(resolvedProfile.email!, PrivacyKind.email),
    ];

    final identityBadgeContent = Padding(
      padding: const EdgeInsets.symmetric(
        horizontal: AppSpacing.s12,
        vertical: AppSpacing.s4,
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
                (resolvedProfile.email == null
                    ? 'Investor Account'
                    : maskPrivateValue(
                        resolvedProfile.email!,
                        PrivacyKind.email,
                      )),
            style: theme.textTheme.labelMedium?.copyWith(
              color: palette.textPrimary,
              fontWeight: FontWeight.w600,
            ),
          ),
        ],
      ),
    );

    final identityBadge = onOpenAccount == null
        ? Container(
            decoration: BoxDecoration(
              color: palette.surface,
              borderRadius: AppRadius.mediumAll,
              border: Border.all(
                color: palette.border,
                width: AppBorderWidth.standard,
              ),
            ),
            child: identityBadgeContent,
          )
        : Semantics(
            button: true,
            label: 'Open account and broker connections',
            child: Tooltip(
              message: 'Manage Account & Broker Connections',
              child: Material(
                color: palette.surface,
                shape: RoundedRectangleBorder(
                  borderRadius: AppRadius.mediumAll,
                  side: BorderSide(
                    color: palette.border,
                    width: AppBorderWidth.standard,
                  ),
                ),
                clipBehavior: Clip.antiAlias,
                child: InkWell(
                  onTap: onOpenAccount,
                  child: identityBadgeContent,
                ),
              ),
            ),
          );

    final semantic =
        theme.extension<AppSemanticColors>() ??
        (isDark ? AppSemanticColors.dark : AppSemanticColors.light);

    final brokerStatusChip =
        onOpenAccount != null && connectedBrokerCount != null
        ? Semantics(
            button: true,
            label: connectedBrokerCount == 0
                ? 'No broker connected. Tap to manage broker connections'
                : '$connectedBrokerCount active broker connected. Tap to manage broker connections',
            child: Tooltip(
              message: 'Manage Broker Connections',
              child: Material(
                color: connectedBrokerCount! > 0
                    ? semantic.positiveSubtle
                    : palette.surfaceSubtle,
                shape: RoundedRectangleBorder(
                  borderRadius: AppRadius.mediumAll,
                  side: BorderSide(
                    color: connectedBrokerCount! > 0
                        ? semantic.positive
                        : palette.border,
                    width: AppBorderWidth.standard,
                  ),
                ),
                clipBehavior: Clip.antiAlias,
                child: InkWell(
                  onTap: onOpenAccount,
                  child: Padding(
                    padding: const EdgeInsets.symmetric(
                      horizontal: AppSpacing.s12,
                      vertical: AppSpacing.s4,
                    ),
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Icon(
                          connectedBrokerCount! > 0
                              ? Icons.link_rounded
                              : Icons.link_off_rounded,
                          size: 14,
                          color: connectedBrokerCount! > 0
                              ? semantic.positive
                              : palette.textSecondary,
                        ),
                        const SizedBox(width: AppSpacing.s4),
                        Text(
                          connectedBrokerCount == 0
                              ? 'No Broker'
                              : connectedBrokerCount == 1
                              ? '1 Broker'
                              : '$connectedBrokerCount Brokers',
                          style: theme.textTheme.labelSmall?.copyWith(
                            color: connectedBrokerCount! > 0
                                ? semantic.positive
                                : palette.textSecondary,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
          )
        : null;

    final actionControls = Wrap(
      spacing: AppSpacing.s8,
      runSpacing: AppSpacing.s8,
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        if (brokerStatusChip != null)
          brokerStatusChip
        else if (connectedBrokerCount == null || connectedBrokerCount == 0)
          const AppStatusBadge(
            label: 'No Broker Connected',
            variant: AppStatusVariant.neutral,
            icon: Icon(Icons.link_off_rounded),
            semanticsLabel: 'No broker account connected',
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
      padding: const EdgeInsets.symmetric(
        horizontal: AppSpacing.s16,
        vertical: AppSpacing.s12,
      ),
      child: LayoutBuilder(
        builder: (context, constraints) {
          final isCompact = constraints.maxWidth < 720;
          final titleBlock = Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(
                'Investment Dashboard',
                style: theme.textTheme.labelSmall?.copyWith(
                  color: palette.interactiveLink,
                  fontWeight: FontWeight.w700,
                  letterSpacing: 0.6,
                ),
              ),
              const SizedBox(height: 2),
              Text(
                greeting,
                style: theme.textTheme.titleLarge?.copyWith(
                  color: palette.textPrimary,
                  fontWeight: FontWeight.w700,
                ),
              ),
              const SizedBox(height: 2),
              Text(
                subtitleParts.join(' • '),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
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
                const SizedBox(height: AppSpacing.s8),
                actionControls,
              ],
            );
          }

          return Row(
            crossAxisAlignment: CrossAxisAlignment.center,
            children: [
              Expanded(child: titleBlock),
              const SizedBox(width: AppSpacing.s12),
              Flexible(child: actionControls),
            ],
          );
        },
      ),
    );
  }
}
