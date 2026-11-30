import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_semantic_colors.dart';
import '../../themes/app_typography.dart';

/// Reusable percentage display component.
class AppPercentageDisplay extends StatelessWidget {
  const AppPercentageDisplay({
    super.key,
    required this.percentage,
    this.label,
    this.isPositive = true,
    this.showSign = true,
    this.supportingText,
    this.size = 16.0,
    this.fontWeight = FontWeight.w600,
    this.alignment = TextAlign.start,
    this.semanticsLabel,
  });

  /// Pre-formatted percentage value string (e.g. "4.25").
  final String percentage;

  /// Optional label.
  final String? label;

  /// Whether percentage is positive or negative (colors accordingly).
  final bool isPositive;

  /// Whether to show leading '+' or '-' sign.
  final bool showSign;

  /// Optional supporting text.
  final String? supportingText;

  /// Font size. Defaults to 16.0.
  final double size;

  /// Font weight. Defaults to [FontWeight.w600].
  final FontWeight fontWeight;

  /// Text alignment.
  final TextAlign alignment;

  /// Accessibility semantic label.
  final String? semanticsLabel;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final semantic = theme.extension<AppSemanticColors>();
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final color = isPositive
        ? (semantic?.positive ?? const Color(0xFF16A34A))
        : (semantic?.negative ?? const Color(0xFFDC2626));

    final style = AppTypography.financialNumber(
      fontSize: size,
      fontWeight: fontWeight,
      color: color,
    );

    final signStr = showSign ? (isPositive ? '+' : '-') : '';
    final displayText = '$signStr$percentage%';

    final labelWidget = label != null && label!.isNotEmpty
        ? Text(
            label!,
            style: theme.textTheme.labelMedium?.copyWith(
              color: palette.textSecondary,
            ),
            textAlign: alignment,
          )
        : null;

    final supportingWidget = supportingText != null && supportingText!.isNotEmpty
        ? Text(
            supportingText!,
            style: theme.textTheme.labelSmall?.copyWith(
              color: palette.textSecondary,
            ),
            textAlign: alignment,
          )
        : null;

    return Semantics(
      label: semanticsLabel ?? '${label != null ? '$label: ' : ''}$displayText',
      child: Column(
        crossAxisAlignment: switch (alignment) {
          TextAlign.center => CrossAxisAlignment.center,
          TextAlign.end => CrossAxisAlignment.end,
          _ => CrossAxisAlignment.start,
        },
        mainAxisSize: MainAxisSize.min,
        children: [
          if (labelWidget != null) ...[
            labelWidget,
            const SizedBox(height: 2.0),
          ],
          Text(displayText, style: style, textAlign: alignment),
          if (supportingWidget != null) ...[
            const SizedBox(height: 2.0),
            supportingWidget,
          ],
        ],
      ),
    );
  }
}
