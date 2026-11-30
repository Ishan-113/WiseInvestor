import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_spacing.dart';

/// Reusable radio button selection control paired with a label and helper text.
class AppRadio<T> extends StatelessWidget {
  const AppRadio({
    super.key,
    required this.value,
    required this.groupValue,
    this.onChanged,
    this.label,
    this.helperText,
    this.enabled = true,
    this.semanticsLabel,
  });

  /// Value represented by this radio option.
  final T value;

  /// Currently selected group value.
  final T? groupValue;

  /// Selection callback.
  final ValueChanged<T?>? onChanged;

  /// Label text displayed alongside option.
  final String? label;

  /// Helper message shown below label.
  final String? helperText;

  /// Enables or disables interaction.
  final bool enabled;

  /// Accessibility semantic label.
  final String? semanticsLabel;

  bool get _isSelected => value == groupValue;
  bool get _isInteractive => enabled && onChanged != null;

  void _handleSelect() {
    if (_isInteractive) {
      onChanged?.call(value);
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

    // Ignore deprecation warning for standalone Radio usage across Flutter SDK versions
    // ignore: deprecated_member_use
    final radioWidget = Radio<T>(
      value: value,
      // ignore: deprecated_member_use
      groupValue: groupValue,
      // ignore: deprecated_member_use
      onChanged: _isInteractive ? (v) => onChanged?.call(v) : null,
      activeColor: colorScheme.primary,
    );

    Widget content = Row(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SizedBox(
          width: 24,
          height: 24,
          child: Center(child: radioWidget),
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
      selected: _isSelected,
      enabled: _isInteractive,
      label: semanticsLabel ?? label,
      child: InkWell(
        onTap: _isInteractive ? _handleSelect : null,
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
