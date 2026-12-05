import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/theme_controller.dart';
import '../../../../shared/themes/theme_scope.dart';

/// User App appearance and workspace preferences section.
///
/// Connects directly to [ThemeController] / [ThemeScope] so theme changes
/// apply immediately across the app and persist via SharedPreferences.
class PreferencesSection extends StatelessWidget {
  const PreferencesSection({super.key, this.themeController});

  final ThemeController? themeController;

  String _modeLabel(ThemeMode mode) {
    return switch (mode) {
      ThemeMode.system => 'System',
      ThemeMode.light => 'Light',
      ThemeMode.dark => 'Dark',
    };
  }

  @override
  Widget build(BuildContext context) {
    final controller = themeController ?? ThemeScope.maybeOf(context);

    if (controller == null) {
      return const AppCard(
        header: AppSectionHeader(
          title: 'Preferences & Appearance',
          subtitle: 'Theme and workspace display configuration',
        ),
        child: AppFeedbackBanner(
          title: 'Theme Preferences Unavailable',
          message:
              'Theme switching requires ThemeScope at the application root.',
          variant: AppFeedbackVariant.info,
        ),
      );
    }

    return ListenableBuilder(
      listenable: controller,
      builder: (context, _) {
        final activeMode = controller.themeMode;

        return AppCard(
          header: AppSectionHeader(
            title: 'Preferences & Appearance',
            subtitle:
                'Theme selection applies immediately and persists locally',
            trailing: AppStatusBadge(
              label: _modeLabel(activeMode),
              variant: AppStatusVariant.info,
            ),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              AppRadio<ThemeMode>(
                value: ThemeMode.system,
                groupValue: activeMode,
                label: 'System',
                helperText: 'Follow your device appearance setting',
                semanticsLabel: 'Theme: System',
                onChanged: (mode) {
                  if (mode != null) controller.setThemeMode(mode);
                },
              ),
              const AppDivider(height: AppSpacing.s8),
              AppRadio<ThemeMode>(
                value: ThemeMode.light,
                groupValue: activeMode,
                label: 'Light',
                helperText: 'Clean light workspace with high contrast',
                semanticsLabel: 'Theme: Light',
                onChanged: (mode) {
                  if (mode != null) controller.setThemeMode(mode);
                },
              ),
              const AppDivider(height: AppSpacing.s8),
              AppRadio<ThemeMode>(
                value: ThemeMode.dark,
                groupValue: activeMode,
                label: 'Dark',
                helperText: 'Low-glare Deep Navy dark workspace (default)',
                semanticsLabel: 'Theme: Dark',
                onChanged: (mode) {
                  if (mode != null) controller.setThemeMode(mode);
                },
              ),
              const AppDivider(),
              const AppInfoRow(
                label: 'Display Currency',
                value: 'INR (₹) • Indian Numbering',
              ),
            ],
          ),
        );
      },
    );
  }
}
