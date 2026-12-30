import 'package:material_ui/material_ui.dart';

import '../../../../core/authentication/auth_service.dart';
import '../../../../core/network/api_client.dart';
import '../../../../core/organizations/organization_context_controller.dart';
import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/theme_controller.dart';
import '../../dashboard/widgets/dashboard_header.dart';
import '../../notifications/data/notification_repository.dart';
import '../../notifications/widgets/notification_preferences_card.dart';
import '../../shared/broker_auth_launcher.dart';
import '../../shared/broker_boundary.dart';
import '../../shared/signup_plan_gate.dart';
import '../../recommendations/data/api_recommendation_repository.dart';
import '../../recommendations/screens/strategy_preferences.dart';
import 'subscription_screen.dart';
import '../data/api_user_profile_repository.dart';
import '../widgets/broker_connections_section.dart';
import '../widgets/execution_ip_section.dart';
import '../widgets/preferences_section.dart';
import '../widgets/profile_section.dart';
import '../widgets/security_section.dart';
import '../widgets/subscription_entry_section.dart';

/// User Account workspace covering:
/// My Profile, Connected Brokers, Preferences / Theme Settings, Notification
/// Settings, Subscription, Security, and Logout.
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
    this.onSignOut,
    this.apiClient,
    this.organizationContext,
    this.selectedSignupTier,
    this.themeController,
    this.hasLocalProfileDraft = false,
    this.onProfileDraftSaved,
    this.onProfileDraftReset,
    this.onSaveLocalProfileDraft,
    this.onDashboard,
    this.onOpenPortfolio,
  });

  final UserDisplayProfile profile;
  final String environmentLabel;
  final BrokerConnectionRepository brokerRepository;
  final NotificationRepository? notificationRepository;
  final UserProfileRepository? profileRepository;
  final BrokerAuthLauncher? authLauncher;
  final AuthService? authService;
  final Future<void> Function()? onSignOut;
  final ApiClient? apiClient;
  final OrganizationContextController? organizationContext;
  final String? selectedSignupTier;
  final ThemeController? themeController;
  final bool hasLocalProfileDraft;
  final ValueChanged<UserDisplayProfile>? onProfileDraftSaved;
  final VoidCallback? onProfileDraftReset;
  final Future<void> Function(UserDisplayProfile updated)?
  onSaveLocalProfileDraft;
  final VoidCallback? onDashboard;
  final VoidCallback? onOpenPortfolio;

  @override
  Widget build(BuildContext context) {
    final profileSection = ProfileSection(
      profile: profile,
      profileRepository: profileRepository,
      hasLocalDraft: hasLocalProfileDraft,
      onDraftSaved: onProfileDraftSaved,
      onDraftReset: onProfileDraftReset,
      onSaveLocalDraft: onSaveLocalProfileDraft,
    );

    final strategyOrganization = organizationContext?.selectedOrganization;
    final strategyRepo = apiClient == null || strategyOrganization == null
        ? null
        : ApiRecommendationRepository(
            apiClient: apiClient!,
            organizationIdProvider: () => strategyOrganization.id,
          );
    Future<Map<String, dynamic>> loadStrategyPreferences() async {
      final auth = authService;
      final generation = auth?.sessionGeneration;
      final accountId = auth?.session.user?['id'];
      final response = await strategyRepo!.strategyPreferences();
      if (auth == null ||
          !auth.isAuthenticated ||
          accountId == null ||
          auth.sessionGeneration != generation ||
          auth.session.user?['id'] != accountId ||
          organizationContext?.selectedOrganization?.id !=
              strategyOrganization?.id ||
          organizationContext?.selectedSlug != strategyOrganization?.slug) {
        return response;
      }
      final membership = activeSignupMembership(auth, organizationContext);
      if (membership?['organization_id'] != strategyOrganization?.id ||
          membership?['organization_slug'] != strategyOrganization?.slug ||
          membership?['strategy_onboarding_required'] != true ||
          response['broker_required'] != false ||
          (response['completed'] != true && response['completed'] != false)) {
        return response;
      }
      final completed = response['completed'] == true;
      if (!completed && membership?['strategy_broker_required'] != true) {
        return response;
      }
      // Only a fresh same-tenant API response, never a local linked-account
      // status, may resume first-time onboarding or reconcile completion.
      final session = auth.session;
      final profile = session.user!;
      auth.updateSession(
        session.copyWith(
          user: {
            ...profile,
            'organizations': [
              for (final row in profile['organizations'] as List)
                if (row is Map<String, dynamic> &&
                    row['organization_id'] == strategyOrganization?.id &&
                    row['organization_slug'] == strategyOrganization?.slug)
                  {
                    ...row,
                    'strategy_broker_required': false,
                    if (completed) 'strategy_onboarding_required': false,
                    if (completed) 'strategy_onboarding_completed': true,
                  }
                else
                  row,
            ],
          },
        ),
      );
      return response;
    }

    final strategyPreferences =
        strategyRepo == null ||
            selectedSignupTier == "FREE" ||
            strategyOrganization == null
        ? null
        : ListenableBuilder(
            listenable: brokerRepository,
            builder: (context, _) {
              // Re-read the server's broker requirement after connection changes;
              // a local linked account never unlocks strategy access by itself.
              final connectionIds =
                  brokerRepository.accounts
                      .where(
                        (account) =>
                            !account.isSimulated &&
                            account.status == BrokerAccountStatus.connected,
                      )
                      .map((account) => account.id)
                      .toList()
                    ..sort();
              final accountId = authService?.session.user?['id'];
              return StrategyPreferencesPicker(
                key: ValueKey(
                  '$accountId:${strategyOrganization.id}:${connectionIds.join(",")}',
                ),
                immersive: false,
                organizationName: strategyOrganization.name,
                load: loadStrategyPreferences,
                save: strategyRepo.saveStrategyPreferences,
                onSaved: () {},
              );
            },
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
      onSignOut: onSignOut,
    );

    final subscriptionSection = SubscriptionEntrySection(
      selectedTier: selectedSignupTier,
      onOpenSubscription:
          authService != null &&
              apiClient != null &&
              organizationContext?.selectedSlug != null
          ? () {
              final slug = organizationContext!.selectedSlug!;
              Navigator.of(context).push(
                MaterialPageRoute<void>(
                  builder: (_) => ListenableBuilder(
                    listenable: authService!,
                    builder: (_, _) {
                      final tier = authService!.session.signupPlanTierFor(slug);
                      return SubscriptionScreen(
                        organizationSlug: slug,
                        organizationName:
                            organizationContext?.selectedOrganization?.name,
                        selectedTier: tier,
                        apiClient: apiClient,
                        onCheckout: (chosen, create) => signupCheckout(
                          authService!,
                          apiClient,
                          slug,
                          chosen,
                          create,
                        ),
                        onHistory: () => signupPaymentHistory(apiClient, slug),
                        onSelectTier: (chosen) => saveSignupTier(
                          authService!,
                          apiClient,
                          slug,
                          chosen,
                        ),
                      );
                    },
                  ),
                ),
              );
            }
          : null,
    );

    return LayoutBuilder(
      builder: (context, constraints) {
        final isWide = constraints.maxWidth >= 920;

        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const AppSectionHeader(title: 'Account & Settings'),
            const SizedBox(height: AppSpacing.s12),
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
                          const SizedBox(height: AppSpacing.s16),
                          notificationPrefs,
                        ],
                        const SizedBox(height: AppSpacing.s16),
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
                        if (strategyPreferences != null) ...[
                          const SizedBox(height: AppSpacing.s16),
                          strategyPreferences,
                        ],
                        const SizedBox(height: AppSpacing.s16),
                        securitySection,
                      ],
                    ),
                  ),
                ],
              )
            else ...[
              profileSection,
              const SizedBox(height: AppSpacing.s16),
              preferencesSection,
              if (strategyPreferences != null) ...[
                const SizedBox(height: AppSpacing.s16),
                strategyPreferences,
              ],
              if (notificationPrefs != null) ...[
                const SizedBox(height: AppSpacing.s16),
                notificationPrefs,
              ],
              const SizedBox(height: AppSpacing.s16),
              subscriptionSection,
              const SizedBox(height: AppSpacing.s16),
              securitySection,
            ],
            const SizedBox(height: AppSpacing.s24),
            const AppDivider(),
            const SizedBox(height: AppSpacing.s16),
            if (apiClient != null &&
                authService != null &&
                organizationContext != null) ...[
              ExecutionIpSection(
                apiClient: apiClient!,
                authService: authService!,
                organizationContext: organizationContext!,
              ),
              const SizedBox(height: AppSpacing.s16),
            ],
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
                  subtitle: 'Broker accounts are kept separate from your platform credentials',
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
              onDashboard: onDashboard,
              onOpenPortfolio: onOpenPortfolio,
            ),
          ],
        );
      },
    );
  }
}
