import 'package:material_ui/material_ui.dart';

/// Reusable tooltip wrapper component.
class AppTooltip extends StatelessWidget {
  const AppTooltip({
    super.key,
    required this.message,
    required this.child,
    this.preferBelow,
    this.verticalOffset,
    this.waitDuration,
    this.showDuration,
  });

  /// Explanatory message to display in the tooltip.
  final String message;

  /// Child widget wrapped by the tooltip.
  final Widget child;

  /// Whether the tooltip should be below the child.
  final bool? preferBelow;

  /// Vertical offset.
  final double? verticalOffset;

  /// Delay before tooltip appears.
  final Duration? waitDuration;

  /// Duration tooltip remains visible.
  final Duration? showDuration;

  @override
  Widget build(BuildContext context) {
    return Tooltip(
      message: message,
      preferBelow: preferBelow,
      verticalOffset: verticalOffset,
      waitDuration: waitDuration ?? const Duration(milliseconds: 300),
      showDuration: showDuration,
      child: child,
    );
  }
}
