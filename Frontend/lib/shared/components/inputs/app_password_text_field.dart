import 'package:material_ui/material_ui.dart';

import 'app_text_field.dart';

/// Password input component with visibility toggle.
///
/// Obscures input by default and provides an interactive toggle icon button
/// to reveal or hide the text.
///
/// **Crucial lifecycle guarantee:** Never disposes parent-supplied
/// [controller] or [focusNode] instances.
class AppPasswordTextField extends StatefulWidget {
  const AppPasswordTextField({
    super.key,
    this.controller,
    this.focusNode,
    this.label = 'Password',
    this.hintText = 'Enter password',
    this.helperText,
    this.errorText,
    this.isRequired = false,
    this.isOptional = false,
    this.enabled = true,
    this.keyboardType = TextInputType.visiblePassword,
    this.textInputAction,
    this.onChanged,
    this.onSubmitted,
    this.validator,
    this.autovalidateMode,
    this.autofocus = false,
    this.semanticsLabel,
  });

  /// TextEditingController supplied by parent. Is not disposed by this widget.
  final TextEditingController? controller;

  /// FocusNode supplied by parent. Is not disposed by this widget.
  final FocusNode? focusNode;

  /// Top field label. Defaults to 'Password'.
  final String? label;

  /// Placeholder hint text.
  final String? hintText;

  /// Informational helper text.
  final String? helperText;

  /// Error text.
  final String? errorText;

  /// Required field indicator.
  final bool isRequired;

  /// Optional field indicator.
  final bool isOptional;

  /// Enables or disables input interaction.
  final bool enabled;

  /// Keyboard type. Defaults to [TextInputType.visiblePassword].
  final TextInputType? keyboardType;

  /// Keyboard action.
  final TextInputAction? textInputAction;

  /// Callback when text changes.
  final ValueChanged<String>? onChanged;

  /// Callback when submitted.
  final ValueChanged<String>? onSubmitted;

  /// Validation callback.
  final FormFieldValidator<String>? validator;

  /// Auto-validation trigger mode.
  final AutovalidateMode? autovalidateMode;

  /// Focuses the input automatically when mounted.
  final bool autofocus;

  /// Accessibility semantic label override.
  final String? semanticsLabel;

  @override
  State<AppPasswordTextField> createState() => _AppPasswordTextFieldState();
}

class _AppPasswordTextFieldState extends State<AppPasswordTextField> {
  bool _obscureText = true;

  void _toggleVisibility() {
    setState(() {
      _obscureText = !_obscureText;
    });
  }

  @override
  Widget build(BuildContext context) {
    final tooltipText = _obscureText ? 'Show password' : 'Hide password';

    final toggleButton = IconButton(
      icon: Icon(
        _obscureText ? Icons.visibility_outlined : Icons.visibility_off_outlined,
      ),
      tooltip: tooltipText,
      onPressed: widget.enabled ? _toggleVisibility : null,
    );

    return AppTextField(
      controller: widget.controller,
      focusNode: widget.focusNode,
      label: widget.label,
      hintText: widget.hintText,
      helperText: widget.helperText,
      errorText: widget.errorText,
      isRequired: widget.isRequired,
      isOptional: widget.isOptional,
      enabled: widget.enabled,
      obscureText: _obscureText,
      suffixIcon: toggleButton,
      keyboardType: widget.keyboardType,
      textInputAction: widget.textInputAction,
      onChanged: widget.onChanged,
      onSubmitted: widget.onSubmitted,
      validator: widget.validator,
      autovalidateMode: widget.autovalidateMode,
      autofocus: widget.autofocus,
      semanticsLabel: widget.semanticsLabel ?? widget.label ?? 'Password field',
    );
  }
}
