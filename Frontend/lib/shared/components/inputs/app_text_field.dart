import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_semantic_colors.dart';
import '../../themes/app_spacing.dart';
import '../form/app_field_label.dart';

/// Reusable, theme-aware text input field for WiseInvestor applications.
///
/// Handles labels, hint text, helper/error text, required fields, prefix/suffix
/// elements, disabled state, and keyboard/focus configuration.
///
/// **Crucial lifecycle guarantee:** Never disposes parent-supplied
/// [controller] or [focusNode] instances.
class AppTextField extends StatelessWidget {
  const AppTextField({
    super.key,
    this.controller,
    this.focusNode,
    this.label,
    this.hintText,
    this.helperText,
    this.errorText,
    this.isRequired = false,
    this.isOptional = false,
    this.prefix,
    this.suffix,
    this.prefixIcon,
    this.suffixIcon,
    this.prefixText,
    this.suffixText,
    this.enabled = true,
    this.readOnly = false,
    this.obscureText = false,
    this.keyboardType,
    this.textInputAction,
    this.onChanged,
    this.onSubmitted,
    this.onTap,
    this.maxLines = 1,
    this.minLines,
    this.validator,
    this.autovalidateMode,
    this.autofocus = false,
    this.semanticsLabel,
  });

  /// TextEditingController supplied by parent. Is not disposed by this widget.
  final TextEditingController? controller;

  /// FocusNode supplied by parent. Is not disposed by this widget.
  final FocusNode? focusNode;

  /// Optional top field label.
  final String? label;

  /// Placeholder hint text.
  final String? hintText;

  /// Informational helper text shown below the input.
  final String? helperText;

  /// Error text shown below the input (overrides [helperText]).
  final String? errorText;

  /// Displays a red asterisk (`*`) when true.
  final bool isRequired;

  /// Displays an `(optional)` badge when true.
  final bool isOptional;

  /// Custom prefix widget.
  final Widget? prefix;

  /// Custom suffix widget.
  final Widget? suffix;

  /// Prefix icon widget.
  final Widget? prefixIcon;

  /// Suffix icon widget.
  final Widget? suffixIcon;

  /// Inline prefix text.
  final String? prefixText;

  /// Inline suffix text.
  final String? suffixText;

  /// Enables or disables input interaction.
  final bool enabled;

  /// Makes the field read-only.
  final bool readOnly;

  /// Obscures input text (for secure entries).
  final bool obscureText;

  /// Keyboard type configuration.
  final TextInputType? keyboardType;

  /// Keyboard action type.
  final TextInputAction? textInputAction;

  /// Callback when text changes.
  final ValueChanged<String>? onChanged;

  /// Callback when submitted via keyboard action.
  final ValueChanged<String>? onSubmitted;

  /// Callback when input area is tapped.
  final VoidCallback? onTap;

  /// Maximum line count (set to 1 for standard single-line input).
  final int? maxLines;

  /// Minimum line count.
  final int? minLines;

  /// Form field validation callback.
  final FormFieldValidator<String>? validator;

  /// Auto-validation trigger mode.
  final AutovalidateMode? autovalidateMode;

  /// Focuses the field immediately when mounted.
  final bool autofocus;

  /// Accessibility label override.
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

    final inputDecoration = InputDecoration(
      filled: true,
      fillColor: enabled ? palette.surface : palette.disabledBackground,
      hintText: hintText,
      hintStyle: theme.textTheme.bodyMedium?.copyWith(
        color: palette.textMuted,
      ),
      contentPadding: const EdgeInsets.symmetric(
        horizontal: AppSpacing.s16,
        vertical: AppSpacing.s12,
      ),
      prefix: prefix,
      suffix: suffix,
      prefixIcon: prefixIcon,
      suffixIcon: suffixIcon,
      prefixText: prefixText,
      suffixText: suffixText,
      prefixStyle: theme.textTheme.bodyMedium?.copyWith(
        color: palette.textSecondary,
      ),
      suffixStyle: theme.textTheme.bodyMedium?.copyWith(
        color: palette.textSecondary,
      ),
      border: border,
      enabledBorder: hasError ? errorBorder : border,
      focusedBorder: hasError ? focusedErrorBorder : focusedBorder,
      errorBorder: errorBorder,
      focusedErrorBorder: focusedErrorBorder,
      disabledBorder: disabledBorder,
      // Hide default error text rendering since AppFieldErrorText handles it cleanly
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
          TextFormField(
            controller: controller,
            focusNode: focusNode,
            enabled: enabled,
            readOnly: readOnly,
            obscureText: obscureText,
            keyboardType: keyboardType,
            textInputAction: textInputAction,
            onChanged: onChanged,
            onFieldSubmitted: onSubmitted,
            onTap: onTap,
            maxLines: maxLines,
            minLines: minLines,
            validator: validator,
            autovalidateMode: autovalidateMode,
            autofocus: autofocus,
            style: theme.textTheme.bodyMedium?.copyWith(
              color: enabled ? palette.textPrimary : palette.textDisabled,
            ),
            decoration: inputDecoration,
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
