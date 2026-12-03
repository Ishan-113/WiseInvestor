import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../data/notification_repository.dart';
import '../models/notification_models.dart';

/// Account Settings card managing backend notification delivery preferences
/// via `GET /api/v1/notifications/preferences/` and
/// `PUT /api/v1/notifications/preferences/`.
class NotificationPreferencesCard extends StatefulWidget {
  const NotificationPreferencesCard({
    super.key,
    required this.notificationRepository,
  });

  final NotificationRepository notificationRepository;

  @override
  State<NotificationPreferencesCard> createState() =>
      _NotificationPreferencesCardState();
}

class _NotificationPreferencesCardState
    extends State<NotificationPreferencesCard> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) {
        widget.notificationRepository.loadPreferences();
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    return ListenableBuilder(
      listenable: widget.notificationRepository,
      builder: (context, _) {
        final repo = widget.notificationRepository;

        return AppCard(
          header: AppSectionHeader(
            title: 'Notification Settings',
            subtitle: 'Configure in-app and email alert preferences for suggestions and executions',
            trailing: repo.isLoadingPreferences
                ? const SizedBox(
                    width: 16,
                    height: 16,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                : null,
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (!repo.supportsPushDelivery) ...[
                const AppFeedbackBanner(
                  title: 'In-App & Email Preferences Active',
                  message: 'In-app notifications are active. Remote device push notifications (FCM/APNs) are not yet configured on this client build.',
                  variant: AppFeedbackVariant.info,
                ),
                const SizedBox(height: AppSpacing.s16),
              ],
              ...NotificationEventCatalog.defaults.map((definition) {
                final inAppEnabled = repo.isPreferenceEnabled(
                  NotificationPreferenceChannel.inApp,
                  definition.eventType,
                  defaultValue: true,
                );
                final emailEnabled = repo.isPreferenceEnabled(
                  NotificationPreferenceChannel.email,
                  definition.eventType,
                  defaultValue: false,
                );

                return Padding(
                  padding: const EdgeInsets.only(bottom: AppSpacing.s12),
                  child: Container(
                    padding: const EdgeInsets.all(AppSpacing.s12),
                    decoration: BoxDecoration(
                      color: palette.surfaceSubtle,
                      borderRadius: AppRadius.mediumAll,
                      border: Border.all(
                        color: palette.border,
                        width: AppBorderWidth.standard,
                      ),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          definition.title,
                          style: theme.textTheme.titleSmall?.copyWith(
                            color: palette.textPrimary,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                        const SizedBox(height: AppSpacing.s4),
                        Text(
                          definition.description,
                          style: theme.textTheme.bodySmall?.copyWith(
                            color: palette.textSecondary,
                          ),
                        ),
                        const SizedBox(height: AppSpacing.s8),
                        Wrap(
                          spacing: AppSpacing.s16,
                          runSpacing: AppSpacing.s8,
                          children: [
                            Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                Text(
                                  'In-App',
                                  style: theme.textTheme.labelMedium?.copyWith(
                                    color: palette.textPrimary,
                                  ),
                                ),
                                const SizedBox(width: AppSpacing.s8),
                                AppSwitch(
                                  value: inAppEnabled,
                                  onChanged: repo.isLoadingPreferences
                                      ? null
                                      : (value) {
                                          repo.updatePreference(
                                            channel:
                                                NotificationPreferenceChannel
                                                    .inApp,
                                            eventType: definition.eventType,
                                            enabled: value,
                                          );
                                        },
                                ),
                              ],
                            ),
                            Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                Text(
                                  'Email',
                                  style: theme.textTheme.labelMedium?.copyWith(
                                    color: palette.textPrimary,
                                  ),
                                ),
                                const SizedBox(width: AppSpacing.s8),
                                AppSwitch(
                                  value: emailEnabled,
                                  onChanged: repo.isLoadingPreferences
                                      ? null
                                      : (value) {
                                          repo.updatePreference(
                                            channel:
                                                NotificationPreferenceChannel
                                                    .email,
                                            eventType: definition.eventType,
                                            enabled: value,
                                          );
                                        },
                                ),
                              ],
                            ),
                          ],
                        ),
                      ],
                    ),
                  ),
                );
              }),
            ],
          ),
        );
      },
    );
  }
}
