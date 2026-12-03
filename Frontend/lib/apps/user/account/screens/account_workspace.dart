import 'package:material_ui/material_ui.dart';

import '../../../../core/authentication/auth_service.dart';
import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/theme_controller.dart';
import '../../dashboard/widgets/dashboard_header.dart';
import '../../notifications/data/notification_repository.dart';
import '../../notifications/widgets/notification_preferences_card.dart';
import '../../shared/broker_auth_launcher.dart';
import '../../shared/broker_boundary.dart';
import '../data/api_user_profile_repository.dart';
import '../widgets/broker_connections_section.dart';
import '../widgets/help_support_section.dart';
import '../widgets/preferences_section.dart';
import '../widgets/profile_section.dart';
import '../widgets/security_section.dart';
import '../widgets/subscription_entry_section.dart';

/// User Account workspace covering:
/// My Profile, Connected Brokers, Preferences / Theme Settings, Notification
/// Settings, Subscription, Security, Help & Support, and Logout.
class AccountWorkspace extends StatelessWidget {
  const AccountWorkspace({
    super.key,
    required this.profile,
    required this.environmentLabel,
    required this.brokerRepository,
    this.notificationRepository,
    this.profileRepository,
    this.authLauncher,
    this.authService,
    this.themeController,
    this.hasLocalProfileDraft = false,
    this.onProfileDraftSaved,
    this.onProfileDraftReset,
    this.onSaveLocalProfileDraft,
  });

  final UserDisplayProfile profile;
  final String environmentLabel;
  final BrokerConnectionRepository brokerRepository;
  final NotificationRepository? notificationRepository;
  final UserProfileRepository? profileRepository;
  final BrokerAuthLauncher? authLauncher;
  final AuthService? authService;
  final ThemeController? themeController;
  final bool hasLocalProfileDraft;
  final ValueChanged<UserDisplayProfile>? onProfileDraftSaved;
  final VoidCallback? onProfileDraftReset;
  final Future<void> Function(UserDisplayProfile updated)?
  onSaveLocalProfileDraft;

  @override
  Widget build(BuildContext context) {
    final profileSection = ProfileSection(
      profile: profile,
      environmentLabel: environmentLabel,
      profileRepository: profileRepository,
      hasLocalDraft: hasLocalProfileDraft,
      onDraftSaved: onProfileDraftSaved,
      onDraftReset: onProfileDraftReset,
      onSaveLocalDraft: onSaveLocalProfileDraft,
    );

    final preferencesSection = PreferencesSection(
      themeController: themeController,
    );

    final notificationPrefs = notificationRepository != null
        ? NotificationPreferencesCard(
            notificationRepository: notificationRepository!,
          )
        : null;

    final securitySection = SecuritySection(
      profile: profile,
      environmentLabel: environmentLabel,
      authService: authService,
    );

    const subscriptionSection = SubscriptionEntrySection();
    const helpSupportSection = HelpSupportSection();

    return LayoutBuilder(
      builder: (context, constraints) {
        final isWide = constraints.maxWidth >= 920;

        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const AppSectionHeader(
              title: 'Account & Settings',
              subtitle: 'Manage your profile, connected brokers, theme & notification preferences, security, and support',
            ),
            const SizedBox(height: AppSpacing.s16),
            if (isWide)
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(
                    flex: 6,
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        profileSection,
                        if (notificationPrefs != null) ...[
                          const SizedBox(height: AppSpacing.s24),
                          notificationPrefs,
                        ],
                        const SizedBox(height: AppSpacing.s24),
                        subscriptionSection,
                      ],
                    ),
                  ),
                  const SizedBox(width: AppSpacing.s24),
                  Expanded(
                    flex: 5,
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        preferencesSection,
                        const SizedBox(height: AppSpacing.s24),
                        securitySection,
                        const SizedBox(height: AppSpacing.s24),
                        helpSupportSection,
                      ],
                    ),
                  ),
                ],
              )
            else ...[
              profileSection,
              const SizedBox(height: AppSpacing.s24),
              preferencesSection,
              if (notificationPrefs != null) ...[
                const SizedBox(height: AppSpacing.s24),
                notificationPrefs,
              ],
              const SizedBox(height: AppSpacing.s24),
              subscriptionSection,
              const SizedBox(height: AppSpacing.s24),
              securitySection,
              const SizedBox(height: AppSpacing.s24),
              helpSupportSection,
            ],
            const SizedBox(height: AppSpacing.s32),
            const AppDivider(),
            const SizedBox(height: AppSpacing.s24),
            ListenableBuilder(
              listenable: brokerRepository,
              builder: (context, _) {
                final usableCount = brokerRepository.usableAccounts.length;
                final totalCount = brokerRepository.accounts.length;
                final statusLabel = usableCount > 0
                    ? '$usableCount Active Broker${usableCount == 1 ? '' : 's'}'
                    : (totalCount > 0
                          ? 'Reconnect Required'
                          : 'No Broker Connected (Optional)');
                final statusVariant = usableCount > 0
                    ? AppStatusVariant.success
                    : (totalCount > 0
                          ? AppStatusVariant.warning
                          : AppStatusVariant.neutral);

                return AppSectionHeader(
                  title: 'Connected Brokers',
                  subtitle: 'Optional broker accounts kept separate from your WiseInvestor credentials',
                  trailing: AppStatusBadge(
                    label: statusLabel,
                    variant: statusVariant,
                  ),
                );
              },
            ),
            const SizedBox(height: AppSpacing.s16),
            BrokerConnectionsSection(
              brokerRepository: brokerRepository,
              authLauncher: authLauncher,
            ),
          ],
        );
      },
    );
  }
}
