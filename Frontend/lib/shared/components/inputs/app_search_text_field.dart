import 'package:material_ui/material_ui.dart';

import 'app_text_field.dart';

/// Reusable search input component.
///
/// Pre-configured with a search prefix icon and an automatic clear action button
/// when input text is non-empty.
///
/// **Crucial lifecycle guarantee:** Never disposes parent-supplied
/// [controller] or [focusNode] instances.
class AppSearchTextField extends StatefulWidget {
  const AppSearchTextField({
    super.key,
    this.controller,
    this.focusNode,
    this.label,
    this.hintText = 'Search...',
    this.helperText,
    this.errorText,
    this.enabled = true,
    this.onChanged,
    this.onSubmitted,
    this.onCleared,
    this.autofocus = false,
    this.semanticsLabel,
  });

  /// TextEditingController supplied by parent. Is not disposed by this widget.
  final TextEditingController? controller;

  /// FocusNode supplied by parent. Is not disposed by this widget.
  final FocusNode? focusNode;

  /// Optional label text.
  final String? label;

  /// Placeholder hint text. Defaults to 'Search...'.
  final String? hintText;

  /// Informational helper text.
  final String? helperText;

  /// Error text.
  final String? errorText;

  /// Enables or disables input interaction.
  final bool enabled;

  /// Callback when text changes.
  final ValueChanged<String>? onChanged;

  /// Callback when submitted via keyboard action.
  final ValueChanged<String>? onSubmitted;

  /// Callback when clear button is tapped.
  final VoidCallback? onCleared;

  /// Focuses the input automatically when mounted.
  final bool autofocus;

  /// Accessibility semantic label override.
  final String? semanticsLabel;

  @override
  State<AppSearchTextField> createState() => _AppSearchTextFieldState();
}

class _AppSearchTextFieldState extends State<AppSearchTextField> {
  TextEditingController? _internalController;

  TextEditingController get _effectiveController =>
      widget.controller ?? _internalController!;

  @override
  void initState() {
    super.initState();
    if (widget.controller == null) {
      _internalController = TextEditingController();
    }
    _effectiveController.addListener(_handleTextChanged);
  }

  @override
  void didUpdateWidget(covariant AppSearchTextField oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.controller != oldWidget.controller) {
      oldWidget.controller?.removeListener(_handleTextChanged);
      if (widget.controller == null) {
        _internalController ??= TextEditingController();
      } else {
        _internalController?.dispose();
        _internalController = null;
      }
      _effectiveController.addListener(_handleTextChanged);
    }
  }

  @override
  void dispose() {
    _effectiveController.removeListener(_handleTextChanged);
    _internalController?.dispose();
    super.dispose();
  }

  void _handleTextChanged() {
    if (mounted) {
      setState(() {});
    }
  }

  void _clearSearch() {
    _effectiveController.clear();
    widget.onChanged?.call('');
    widget.onCleared?.call();
  }

  @override
  Widget build(BuildContext context) {
    final hasText = _effectiveController.text.isNotEmpty;

    final clearButton = hasText && widget.enabled
        ? IconButton(
            icon: const Icon(Icons.clear_outlined),
            tooltip: 'Clear search',
            onPressed: _clearSearch,
          )
        : null;

    return AppTextField(
      controller: _effectiveController,
      focusNode: widget.focusNode,
      label: widget.label,
      hintText: widget.hintText,
      helperText: widget.helperText,
      errorText: widget.errorText,
      enabled: widget.enabled,
      prefixIcon: const Icon(Icons.search_outlined),
      suffixIcon: clearButton,
      keyboardType: TextInputType.text,
      textInputAction: TextInputAction.search,
      onChanged: widget.onChanged,
      onSubmitted: widget.onSubmitted,
      autofocus: widget.autofocus,
      semanticsLabel: widget.semanticsLabel ?? widget.label ?? 'Search field',
    );
  }
}
