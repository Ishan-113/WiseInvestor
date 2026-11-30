import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_spacing.dart';

/// Reusable empty state component.
class AppEmptyState extends StatelessWidget {
  const AppEmptyState({
    super.key,
    required this.title,
    this.description,
    this.icon,
    this.action,
    this.padding = const EdgeInsets.all(AppSpacing.s32),
  });

  /// Main title heading.
  final String title;

  /// Supporting description.
  final String? description;

  /// Optional icon or illustration widget.
  final Widget? icon;

  /// Optional action widget (e.g. AppButton).
  final Widget? action;

  /// Outer padding. Defaults to 32px all around.
  final EdgeInsetsGeometry padding;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    return Center(
      child: Padding(
        padding: padding,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.center,
          children: [
            if (icon != null) ...[
              IconTheme(
                data: IconThemeData(
                  size: 48,
                  color: palette.textMuted,
                ),
                child: icon!,
              ),
              const SizedBox(height: AppSpacing.s16),
            ],
            Text(
              title,
              style: theme.textTheme.titleLarge?.copyWith(
                fontWeight: FontWeight.w600,
                color: palette.textPrimary,
              ),
              textAlign: TextAlign.center,
            ),
            if (description != null && description!.isNotEmpty) ...[
              const SizedBox(height: AppSpacing.s8),
              Text(
                description!,
                style: theme.textTheme.bodyMedium?.copyWith(
                  color: palette.textSecondary,
                ),
                textAlign: TextAlign.center,
              ),
            ],
            if (action != null) ...[
              const SizedBox(height: AppSpacing.s24),
              action!,
            ],
          ],
        ),
      ),
    );
  }
}
