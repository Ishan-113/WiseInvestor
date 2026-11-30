import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_semantic_colors.dart';
import '../../themes/app_spacing.dart';

/// Reusable field label component for form inputs.
///
/// Supports required asterisks (`*`), `(optional)` badges, enabled/disabled
/// styling, and consistent Inter typography and spacing.
class AppFieldLabel extends StatelessWidget {
  const AppFieldLabel({
    super.key,
    required this.label,
    this.isRequired = false,
    this.isOptional = false,
    this.enabled = true,
  });

  /// Main text for the label.
  final String label;

  /// Appends a prominent required indicator (`*`).
  final bool isRequired;

  /// Appends a subtle `(optional)` badge.
  final bool isOptional;

  /// Whether the associated form field is enabled.
  final bool enabled;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colorScheme = theme.colorScheme;
    final semantic = theme.extension<AppSemanticColors>();

    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final textColor = enabled ? palette.textPrimary : palette.textDisabled;
    final subTextColor = enabled ? palette.textSecondary : palette.textDisabled;

    return Padding(
      padding: const EdgeInsets.only(bottom: 6.0),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.center,
        children: [
          Flexible(
            child: Text(
              label,
              style: theme.textTheme.labelMedium?.copyWith(
                color: textColor,
                fontWeight: FontWeight.w600,
              ),
            ),
          ),
          if (isRequired) ...[
            const SizedBox(width: AppSpacing.s4),
            Text(
              '*',
              style: theme.textTheme.labelMedium?.copyWith(
                color: enabled
                    ? (semantic?.negative ?? colorScheme.error)
                    : palette.textDisabled,
                fontWeight: FontWeight.bold,
              ),
            ),
          ] else if (isOptional) ...[
            const SizedBox(width: AppSpacing.s4),
            Text(
              '(optional)',
              style: theme.textTheme.labelSmall?.copyWith(
                color: subTextColor,
                fontStyle: FontStyle.italic,
              ),
            ),
          ],
        ],
      ),
    );
  }
}

/// Helper component to display helper text or validation error text below form fields.
class AppFieldErrorText extends StatelessWidget {
  const AppFieldErrorText({
    super.key,
    this.helperText,
    this.errorText,
    this.enabled = true,
  });

  /// Optional static helper guidance text.
  final String? helperText;

  /// Optional validation error message (takes visual precedence over [helperText]).
  final String? errorText;

  /// Whether the associated field is enabled.
  final bool enabled;

  @override
  Widget build(BuildContext context) {
    final hasError = errorText != null && errorText!.isNotEmpty;
    final hasHelper = helperText != null && helperText!.isNotEmpty;

    if (!hasError && !hasHelper) {
      return const SizedBox.shrink();
    }

    final theme = Theme.of(context);
    final colorScheme = theme.colorScheme;
    final semantic = theme.extension<AppSemanticColors>();

    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final text = hasError ? errorText! : helperText!;
    final textColor = hasError
        ? (semantic?.negative ?? colorScheme.error)
        : (enabled ? palette.textSecondary : palette.textDisabled);

    return Padding(
      padding: const EdgeInsets.only(top: AppSpacing.s4),
      child: Text(
        text,
        style: theme.textTheme.labelSmall?.copyWith(
          color: textColor,
        ),
      ),
    );
  }
}
