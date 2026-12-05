import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../data/notification_repository.dart';
import '../models/notification_models.dart';

/// Account notification delivery preferences.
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
      if (mounted) widget.notificationRepository.loadPreferences();
    });
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final palette = theme.brightness == Brightness.dark
        ? AppColors.dark
        : AppColors.light;

    return ListenableBuilder(
      listenable: widget.notificationRepository,
      builder: (context, _) {
        final repo = widget.notificationRepository;
        final labelStyle = theme.textTheme.labelSmall?.copyWith(
          color: palette.textMuted,
          fontWeight: FontWeight.w600,
        );

        return AppCard(
          header: AppSectionHeader(
            title: 'Notification Settings',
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
              Row(
                children: [
                  const Expanded(flex: 5, child: SizedBox()),
                  SizedBox(width: 72, child: Center(child: Text('In-App', style: labelStyle))),
                  SizedBox(width: 72, child: Center(child: Text('Email', style: labelStyle))),
                ],
              ),
              const SizedBox(height: AppSpacing.s4),
              for (var index = 0; index < NotificationEventCatalog.defaults.length; index++) ...[
                if (index > 0) const AppDivider(),
                _PreferenceRow(
                  title: NotificationEventCatalog.defaults[index].title,
                  inAppEnabled: repo.isPreferenceEnabled(
                    NotificationPreferenceChannel.inApp,
                    NotificationEventCatalog.defaults[index].eventType,
                    defaultValue: true,
                  ),
                  emailEnabled: repo.isPreferenceEnabled(
                    NotificationPreferenceChannel.email,
                    NotificationEventCatalog.defaults[index].eventType,
                    defaultValue: false,
                  ),
                  enabled: !repo.isLoadingPreferences,
                  palette: palette,
                  onChanged: (channel, value) => repo.updatePreference(
                    channel: channel,
                    eventType: NotificationEventCatalog.defaults[index].eventType,
                    enabled: value,
                  ),
                ),
              ],
              if (!repo.supportsPushDelivery) ...[
                const SizedBox(height: AppSpacing.s8),
                Text(
                  'Remote push delivery is not configured on this client.',
                  style: theme.textTheme.labelSmall?.copyWith(
                    color: palette.textMuted,
                  ),
                ),
              ],
            ],
          ),
        );
      },
    );
  }
}

class _PreferenceRow extends StatelessWidget {
  const _PreferenceRow({
    required this.title,
    required this.inAppEnabled,
    required this.emailEnabled,
    required this.enabled,
    required this.palette,
    required this.onChanged,
  });

  final String title;
  final bool inAppEnabled;
  final bool emailEnabled;
  final bool enabled;
  final AppColorPalette palette;
  final void Function(NotificationPreferenceChannel, bool) onChanged;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final titleWidget = Text(
      title,
      style: theme.textTheme.bodySmall?.copyWith(
        color: palette.textPrimary,
        fontWeight: FontWeight.w600,
      ),
    );
    final inApp = SizedBox(
      width: 72,
      child: Center(
        child: AppSwitch(
          value: inAppEnabled,
          onChanged: enabled
              ? (value) => onChanged(NotificationPreferenceChannel.inApp, value)
              : null,
        ),
      ),
    );
    final email = SizedBox(
      width: 72,
      child: Center(
        child: AppSwitch(
          value: emailEnabled,
          onChanged: enabled
              ? (value) => onChanged(NotificationPreferenceChannel.email, value)
              : null,
        ),
      ),
    );

    return Padding(
      padding: const EdgeInsets.symmetric(vertical: AppSpacing.s4),
      child: LayoutBuilder(
        builder: (context, constraints) {
          if (constraints.maxWidth < 340) {
            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                titleWidget,
                Row(
                  mainAxisAlignment: MainAxisAlignment.end,
                  children: [
                    Text('In-App', style: theme.textTheme.labelSmall),
                    inApp,
                    Text('Email', style: theme.textTheme.labelSmall),
                    email,
                  ],
                ),
              ],
            );
          }

          return Row(
            children: [
              Expanded(flex: 5, child: titleWidget),
              inApp,
              email,
            ],
          );
        },
      ),
    );
  }
}
