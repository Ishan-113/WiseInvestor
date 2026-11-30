import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_typography.dart';

/// Reusable price display component with optional label and supporting text.
class AppPriceDisplay extends StatelessWidget {
  const AppPriceDisplay({
    super.key,
    required this.price,
    this.label,
    this.currencySymbol = '\$',
    this.supportingText,
    this.size = 20.0,
    this.fontWeight = FontWeight.w600,
    this.alignment = TextAlign.start,
    this.semanticsLabel,
  });

  /// Pre-formatted price string (e.g. "1,234.50").
  final String price;

  /// Optional top label.
  final String? label;

  /// Currency symbol prefix. Defaults to "$".
  final String currencySymbol;

  /// Optional supporting text below price.
  final String? supportingText;

  /// Font size. Defaults to 20.0.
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
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final priceStyle = AppTypography.financialNumber(
      fontSize: size,
      fontWeight: fontWeight,
      color: palette.textPrimary,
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

    final priceRow = Row(
      mainAxisSize: MainAxisSize.min,
      mainAxisAlignment: switch (alignment) {
        TextAlign.center => MainAxisAlignment.center,
        TextAlign.end => MainAxisAlignment.end,
        _ => MainAxisAlignment.start,
      },
      crossAxisAlignment: CrossAxisAlignment.baseline,
      textBaseline: TextBaseline.alphabetic,
      children: [
        if (currencySymbol.isNotEmpty)
          Text(currencySymbol, style: priceStyle),
        Text(price, style: priceStyle),
      ],
    );

    return Semantics(
      label: semanticsLabel ?? '${label != null ? '$label: ' : ''}$currencySymbol$price',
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
          priceRow,
          if (supportingWidget != null) ...[
            const SizedBox(height: 2.0),
            supportingWidget,
          ],
        ],
      ),
    );
  }
}
