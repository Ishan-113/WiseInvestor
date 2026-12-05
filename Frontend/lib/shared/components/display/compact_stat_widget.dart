import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_spacing.dart';
import '../../themes/app_typography.dart';
import '../layout/app_card.dart';
import 'app_financial_value.dart';

/// Compact, monospaced numerical summary card for terminal metric displays
/// (e.g., Net Worth, Available Funds, Intraday P&L, Invested Capital).
class AppCompactStatWidget extends StatelessWidget {
  const AppCompactStatWidget({
    super.key,
    required this.label,
    required this.value,
    this.changePercentage,
    this.changeAmount,
    this.isPositive,
    this.supportingText,
    this.icon,
    this.onTap,
    this.valueFontSize = 18.0,
    this.padding = AppSpacing.compactPadding,
  });

  /// Metric title or label.
  final String label;

  /// Pre-formatted main financial value (e.g. "₹12,45,000.00" or "—").
  final String value;

  /// Optional change percentage (e.g. "+1.25%").
  final String? changePercentage;

  /// Optional change amount (e.g. "+₹15,400.00").
  final String? changeAmount;

  /// Whether state is positive (true), negative (false), or neutral (null).
  final bool? isPositive;

  /// Optional supporting text below value.
  final String? supportingText;

  /// Optional metric icon.
  final IconData? icon;

  /// Optional tap callback.
  final VoidCallback? onTap;

  /// Value font size. Defaults to 18.0.
  final double valueFontSize;

  /// Content padding. Defaults to [AppSpacing.compactPadding].
  final EdgeInsetsGeometry padding;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final valueState = switch (isPositive) {
      true => AppFinancialValueState.positive,
      false => AppFinancialValueState.negative,
      null => AppFinancialValueState.normal,
    };

    final hasChange = (changePercentage != null && changePercentage!.isNotEmpty) ||
        (changeAmount != null && changeAmount!.isNotEmpty);

    return AppCard(
      onTap: onTap,
      padding: padding,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Expanded(
                child: Text(
                  label,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: theme.textTheme.labelMedium?.copyWith(
                    color: palette.textSecondary,
                    fontWeight: AppTypography.medium,
                  ),
                ),
              ),
              if (icon != null)
                Icon(
                  icon,
                  size: 16,
                  color: palette.textMuted,
                ),
            ],
          ),
          const SizedBox(height: AppSpacing.s4),
          AppFinancialValue(
            value: value,
            state: valueState,
            size: valueFontSize,
            fontWeight: AppTypography.semiBold,
          ),
          if (hasChange || (supportingText != null && supportingText!.isNotEmpty)) ...[
            const SizedBox(height: AppSpacing.s4),
            Row(
              children: [
                if (hasChange) ...[
                  Text(
                    [
                      if (changeAmount != null) changeAmount,
                      if (changePercentage != null) '($changePercentage)',
                    ].join(' '),
                    style: AppTypography.financialNumber(
                      fontSize: 12,
                      fontWeight: AppTypography.medium,
                      color: switch (isPositive) {
                        true => isDark ? const Color(0xFF22C55E) : const Color(0xFF16A34A),
                        false => isDark ? const Color(0xFFEF4444) : const Color(0xFFDC2626),
                        null => palette.textSecondary,
                      },
                    ),
                  ),
                  if (supportingText != null && supportingText!.isNotEmpty)
                    const SizedBox(width: AppSpacing.s8),
                ],
                if (supportingText != null && supportingText!.isNotEmpty)
                  Expanded(
                    child: Text(
                      supportingText!,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: theme.textTheme.labelSmall?.copyWith(
                        color: palette.textMuted,
                      ),
                    ),
                  ),
              ],
            ),
          ],
        ],
      ),
    );
  }
}
