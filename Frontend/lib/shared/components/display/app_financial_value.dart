import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_semantic_colors.dart';
import '../../themes/app_typography.dart';

/// Visual state variants for financial values.
enum AppFinancialValueState {
  normal,
  positive,
  negative,
}

/// Reusable financial value display component adhering to institutional guidelines.
///
/// Supports pre-formatted values, prefixes, suffixes, labels, supporting text,
/// tabular number formatting, and semantic colors for positive/negative states.
class AppFinancialValue extends StatelessWidget {
  const AppFinancialValue({
    super.key,
    required this.value,
    this.label,
    this.prefix,
    this.suffix,
    this.supportingText,
    this.state = AppFinancialValueState.normal,
    this.size = 20.0,
    this.fontWeight = FontWeight.w600,
    this.alignment = TextAlign.start,
    this.semanticsLabel,
  });

  /// Pre-formatted financial value string (e.g. "$1,234,567.89" or "+12.45%").
  final String value;

  /// Optional label displayed above or alongside value.
  final String? label;

  /// Optional prefix string (e.g. "$").
  final String? prefix;

  /// Optional suffix string (e.g. "%" or " USD").
  final String? suffix;

  /// Optional supporting text displayed below value.
  final String? supportingText;

  /// Semantic financial state (normal, positive, negative).
  final AppFinancialValueState state;

  /// Font size for the value. Defaults to 20.0.
  final double size;

  /// Font weight for the value. Defaults to [FontWeight.w600].
  final FontWeight fontWeight;

  /// Text alignment. Defaults to [TextAlign.start].
  final TextAlign alignment;

  /// Accessibility semantic label override.
  final String? semanticsLabel;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final semantic = theme.extension<AppSemanticColors>();
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final valueColor = switch (state) {
      AppFinancialValueState.normal => palette.textPrimary,
      AppFinancialValueState.positive => semantic?.positive ?? const Color(0xFF16A34A),
      AppFinancialValueState.negative => semantic?.negative ?? const Color(0xFFDC2626),
    };

    final valueStyle = AppTypography.financialNumber(
      fontSize: size,
      fontWeight: fontWeight,
      color: valueColor,
    );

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

    final valueRow = Row(
      mainAxisSize: MainAxisSize.min,
      mainAxisAlignment: switch (alignment) {
        TextAlign.center => MainAxisAlignment.center,
        TextAlign.end => MainAxisAlignment.end,
        _ => MainAxisAlignment.start,
      },
      crossAxisAlignment: CrossAxisAlignment.baseline,
      textBaseline: TextBaseline.alphabetic,
      children: [
        if (prefix != null && prefix!.isNotEmpty)
          Text(prefix!, style: valueStyle),
        Text(value, style: valueStyle),
        if (suffix != null && suffix!.isNotEmpty)
          Text(suffix!, style: valueStyle),
      ],
    );

    final fullContent = Column(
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
        valueRow,
        if (supportingWidget != null) ...[
          const SizedBox(height: 2.0),
          supportingWidget,
        ],
      ],
    );

    final semanticText = semanticsLabel ??
        '${label != null ? '$label: ' : ''}${prefix ?? ''}$value${suffix ?? ''}';

    return Semantics(
      label: semanticText,
      child: fullContent,
    );
  }
}
