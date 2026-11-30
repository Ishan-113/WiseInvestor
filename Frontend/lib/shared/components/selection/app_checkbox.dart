import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_spacing.dart';

/// Reusable checkbox selection control paired with a label and helper text.
///
/// Tapping either the checkbox or the label row toggles the selection state.
class AppCheckbox extends StatelessWidget {
  const AppCheckbox({
    super.key,
    required this.value,
    this.onChanged,
    this.label,
    this.helperText,
    this.enabled = true,
    this.tristate = false,
    this.semanticsLabel,
  });

  /// Selection state value.
  final bool? value;

  /// Callback when state toggles.
  final ValueChanged<bool?>? onChanged;

  /// Text label displayed alongside the checkbox.
  final String? label;

  /// Helper message shown below label.
  final String? helperText;

  /// Enables or disables interaction.
  final bool enabled;

  /// Allows null indeterminate state when true.
  final bool tristate;

  /// Accessibility semantic label.
  final String? semanticsLabel;

  bool get _isInteractive => enabled && onChanged != null;

  void _handleToggle() {
    if (!_isInteractive) {
      return;
    }
    if (tristate) {
      if (value == false) {
        onChanged?.call(true);
      } else if (value == true) {
        onChanged?.call(null);
      } else {
        onChanged?.call(false);
      }
    } else {
      onChanged?.call(!(value ?? false));
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colorScheme = theme.colorScheme;

    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final labelColor = enabled ? palette.textPrimary : palette.textDisabled;
    final helperColor = enabled ? palette.textSecondary : palette.textDisabled;

    final checkboxWidget = Checkbox(
      value: value,
      tristate: tristate,
      onChanged: _isInteractive ? (v) => onChanged?.call(v) : null,
      activeColor: colorScheme.primary,
      checkColor: palette.onInteractivePrimary,
      side: BorderSide(
        color: enabled ? palette.borderStrong : palette.border,
        width: AppBorderWidth.standard,
      ),
      shape: const RoundedRectangleBorder(
        borderRadius: AppRadius.smallAll,
      ),
    );

    Widget content = Row(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SizedBox(
          width: 24,
          height: 24,
          child: Center(child: checkboxWidget),
        ),
        if (label != null && label!.isNotEmpty) ...[
          const SizedBox(width: AppSpacing.s12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(
                  label!,
                  style: theme.textTheme.bodyMedium?.copyWith(
                    color: labelColor,
                  ),
                ),
                if (helperText != null && helperText!.isNotEmpty) ...[
                  const SizedBox(height: 2.0),
                  Text(
                    helperText!,
                    style: theme.textTheme.labelSmall?.copyWith(
                      color: helperColor,
                    ),
                  ),
                ],
              ],
            ),
          ),
        ],
      ],
    );

    return Semantics(
      checked: value ?? false,
      enabled: _isInteractive,
      label: semanticsLabel ?? label,
      child: InkWell(
        onTap: _isInteractive ? _handleToggle : null,
        borderRadius: AppRadius.smallAll,
        child: Padding(
          padding: const EdgeInsets.symmetric(
            vertical: AppSpacing.s4,
            horizontal: AppSpacing.s4,
          ),
          child: content,
        ),
      ),
    );
  }
}
