import 'package:material_ui/material_ui.dart';

import '../../themes/app_semantic_colors.dart';
import '../../themes/app_spacing.dart';
import '../../themes/app_typography.dart';

/// Financial movement direction.
enum AppGainLossDirection {
  positive,
  negative,
  neutral,
}

/// Reusable indicator for positive, negative, and neutral financial movement.
class AppGainLossIndicator extends StatelessWidget {
  const AppGainLossIndicator({
    super.key,
    required this.text,
    this.direction = AppGainLossDirection.neutral,
    this.showIcon = true,
    this.label,
    this.fontSize = 14.0,
    this.semanticsLabel,
  });

  /// Formatted value text (e.g. "+$1,200.50" or "+4.25%").
  final String text;

  /// Direction of movement (positive, negative, neutral).
  final AppGainLossDirection direction;

  /// Whether to display the directional trend icon (arrow up/down/dash).
  final bool showIcon;

  /// Optional supporting label.
  final String? label;

  /// Font size. Defaults to 14.0.
  final double fontSize;

  /// Accessibility semantic label.
  final String? semanticsLabel;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final semantic = theme.extension<AppSemanticColors>();

    final color = switch (direction) {
      AppGainLossDirection.positive => semantic?.positive ?? const Color(0xFF16A34A),
      AppGainLossDirection.negative => semantic?.negative ?? const Color(0xFFDC2626),
      AppGainLossDirection.neutral => theme.colorScheme.onSurfaceVariant,
    };

    final iconData = switch (direction) {
      AppGainLossDirection.positive => Icons.arrow_upward_rounded,
      AppGainLossDirection.negative => Icons.arrow_downward_rounded,
      AppGainLossDirection.neutral => Icons.remove_rounded,
    };

    final textStyle = AppTypography.financialNumber(
      fontSize: fontSize,
      fontWeight: FontWeight.w600,
      color: color,
    );

    final indicatorRow = Row(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.center,
      children: [
        if (showIcon) ...[
          Icon(
            iconData,
            size: fontSize + 2,
            color: color,
          ),
          const SizedBox(width: AppSpacing.s4),
        ],
        Text(text, style: textStyle),
      ],
    );

    final fullContent = label != null && label!.isNotEmpty
        ? Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(
                label!,
                style: theme.textTheme.labelMedium?.copyWith(
                  color: theme.colorScheme.onSurfaceVariant,
                ),
              ),
              const SizedBox(height: 2.0),
              indicatorRow,
            ],
          )
        : indicatorRow;

    final directionDescription = switch (direction) {
      AppGainLossDirection.positive => 'Gain of $text',
      AppGainLossDirection.negative => 'Loss of $text',
      AppGainLossDirection.neutral => 'Neutral $text',
    };

    return Semantics(
      label: semanticsLabel ?? '${label != null ? '$label: ' : ''}$directionDescription',
      child: fullContent,
    );
  }
}
