import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_spacing.dart';

/// Reusable binary toggle switch control.
class AppSwitch extends StatelessWidget {
  const AppSwitch({
    super.key,
    required this.value,
    this.onChanged,
    this.label,
    this.subtitle,
    this.helperText,
    this.enabled = true,
    this.semanticsLabel,
  });

  /// Current switch state.
  final bool value;

  /// Callback when toggled.
  final ValueChanged<bool>? onChanged;

  /// Main label text.
  final String? label;

  /// Subtitle or descriptive text.
  final String? subtitle;

  /// Helper message text.
  final String? helperText;

  /// Enables or disables interaction.
  final bool enabled;

  /// Accessibility semantic label.
  final String? semanticsLabel;

  bool get _isInteractive => enabled && onChanged != null;

  void _handleToggle() {
    if (_isInteractive) {
      onChanged?.call(!value);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colorScheme = theme.colorScheme;

    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final labelColor = enabled ? palette.textPrimary : palette.textDisabled;
    final subColor = enabled ? palette.textSecondary : palette.textDisabled;

    final subText = subtitle ?? helperText;

    final switchWidget = Switch(
      value: value,
      onChanged: _isInteractive ? (v) => onChanged?.call(v) : null,
      activeTrackColor: colorScheme.primary,
      materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
    );

    Widget content = Row(
      mainAxisAlignment: MainAxisAlignment.spaceBetween,
      crossAxisAlignment: CrossAxisAlignment.center,
      children: [
        if (label != null && label!.isNotEmpty)
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(
                  label!,
                  style: theme.textTheme.bodyMedium?.copyWith(
                    color: labelColor,
                    fontWeight: FontWeight.w500,
                  ),
                ),
                if (subText != null && subText.isNotEmpty) ...[
                  const SizedBox(height: 2.0),
                  Text(
                    subText,
                    style: theme.textTheme.labelSmall?.copyWith(
                      color: subColor,
                    ),
                  ),
                ],
              ],
            ),
          ),
        switchWidget,
      ],
    );

    return Semantics(
      toggled: value,
      enabled: _isInteractive,
      label: semanticsLabel ?? label,
      child: InkWell(
        onTap: _isInteractive ? _handleToggle : null,
        borderRadius: AppRadius.mediumAll,
        child: LayoutBuilder(
          builder: (context, constraints) {
            final horizontalPadding = constraints.maxWidth < 80
                ? AppSpacing.s4
                : AppSpacing.s8;
            return Padding(
              padding: EdgeInsets.symmetric(
                vertical: AppSpacing.s4,
                horizontal: horizontalPadding,
              ),
              child: content,
            );
          },
        ),
      ),
    );
  }
}
