import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_semantic_colors.dart';
import '../../themes/app_spacing.dart';
import '../form/app_field_label.dart';

/// Single-selection dropdown component adhering to WiseInvestor design system standards.
class AppDropdown<T> extends StatelessWidget {
  const AppDropdown({
    super.key,
    required this.items,
    this.value,
    this.onChanged,
    this.label,
    this.hintText,
    this.helperText,
    this.errorText,
    this.isRequired = false,
    this.isOptional = false,
    this.enabled = true,
    this.prefixIcon,
    this.validator,
    this.autovalidateMode,
    this.semanticsLabel,
  });

  /// Dropdown menu items.
  final List<DropdownMenuItem<T>> items;

  /// Currently selected item value.
  final T? value;

  /// Selection change callback.
  final ValueChanged<T?>? onChanged;

  /// Top label text.
  final String? label;

  /// Placeholder hint text.
  final String? hintText;

  /// Helper message text shown below field.
  final String? helperText;

  /// Validation error text shown below field.
  final String? errorText;

  /// Indicates a required field (`*`).
  final bool isRequired;

  /// Indicates an optional field `(optional)`.
  final bool isOptional;

  /// Enables or disables selection interaction.
  final bool enabled;

  /// Optional prefix icon widget.
  final Widget? prefixIcon;

  /// Validation callback.
  final FormFieldValidator<T>? validator;

  /// Auto-validation trigger mode.
  final AutovalidateMode? autovalidateMode;

  /// Accessibility semantic label.
  final String? semanticsLabel;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colorScheme = theme.colorScheme;
    final semantic = theme.extension<AppSemanticColors>();

    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final hasError = errorText != null && errorText!.isNotEmpty;

    final border = OutlineInputBorder(
      borderRadius: AppRadius.mediumAll,
      borderSide: BorderSide(
        color: palette.border,
        width: AppBorderWidth.standard,
      ),
    );

    final focusedBorder = OutlineInputBorder(
      borderRadius: AppRadius.mediumAll,
      borderSide: BorderSide(
        color: colorScheme.primary,
        width: AppBorderWidth.focus,
      ),
    );

    final errorBorder = OutlineInputBorder(
      borderRadius: AppRadius.mediumAll,
      borderSide: BorderSide(
        color: semantic?.negative ?? colorScheme.error,
        width: AppBorderWidth.standard,
      ),
    );

    final focusedErrorBorder = OutlineInputBorder(
      borderRadius: AppRadius.mediumAll,
      borderSide: BorderSide(
        color: semantic?.negative ?? colorScheme.error,
        width: AppBorderWidth.focus,
      ),
    );

    final disabledBorder = OutlineInputBorder(
      borderRadius: AppRadius.mediumAll,
      borderSide: BorderSide(
        color: palette.disabledBackground,
        width: AppBorderWidth.standard,
      ),
    );

    final decoration = InputDecoration(
      filled: true,
      fillColor: enabled ? palette.surface : palette.disabledBackground,
      hintText: hintText,
      hintStyle: theme.textTheme.bodyMedium?.copyWith(color: palette.textMuted),
      contentPadding: const EdgeInsets.symmetric(
        horizontal: AppSpacing.s16,
        vertical: AppSpacing.s12,
      ),
      prefixIcon: prefixIcon,
      border: border,
      enabledBorder: hasError ? errorBorder : border,
      focusedBorder: hasError ? focusedErrorBorder : focusedBorder,
      errorBorder: errorBorder,
      focusedErrorBorder: focusedErrorBorder,
      disabledBorder: disabledBorder,
      errorStyle: const TextStyle(height: 0, fontSize: 0),
    );

    return Semantics(
      label: semanticsLabel ?? label ?? hintText,
      enabled: enabled,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          if (label != null && label!.isNotEmpty)
            AppFieldLabel(
              label: label!,
              isRequired: isRequired,
              isOptional: isOptional,
              enabled: enabled,
            ),
          DropdownButtonFormField<T>(
            initialValue: value,
            isExpanded: true,
            items: items,
            onChanged: enabled ? onChanged : null,
            validator: validator,
            autovalidateMode: autovalidateMode,
            decoration: decoration,
            dropdownColor: palette.surface,
            style: theme.textTheme.bodyMedium?.copyWith(
              color: enabled ? palette.textPrimary : palette.textDisabled,
            ),
            icon: Icon(
              Icons.expand_more_outlined,
              color: enabled ? palette.textSecondary : palette.textDisabled,
            ),
          ),
          if (hasError || (helperText != null && helperText!.isNotEmpty))
            AppFieldErrorText(
              helperText: helperText,
              errorText: errorText,
              enabled: enabled,
            ),
        ],
      ),
    );
  }
}
