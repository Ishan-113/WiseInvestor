import 'package:material_ui/material_ui.dart';

import '../../../apps/user/markets/models/market_models.dart';
import '../../themes/app_colors.dart';
import '../../themes/app_spacing.dart';
import '../../themes/app_typography.dart';

/// Reusable compact market ticker strip displaying live/snapshot market indices.
class AppMarketTickerHeader extends StatelessWidget {
  const AppMarketTickerHeader({
    super.key,
    required this.indices,
    this.onSelectIndex,
    this.backgroundColor,
  });

  /// List of market index items.
  final List<MarketIndexQuote> indices;

  /// Callback when a ticker item is tapped.
  final ValueChanged<MarketIndexQuote>? onSelectIndex;

  /// Background color override.
  final Color? backgroundColor;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    if (indices.isEmpty) {
      return const SizedBox.shrink();
    }

    final bg = backgroundColor ?? palette.surfaceSubtle;

    return Container(
      height: 36.0,
      decoration: BoxDecoration(
        color: bg,
        border: Border(
          bottom: BorderSide(
            color: palette.border,
            width: AppBorderWidth.standard,
          ),
        ),
      ),
      child: ListView.separated(
        scrollDirection: Axis.horizontal,
        padding: const EdgeInsets.symmetric(horizontal: AppSpacing.s12),
        itemCount: indices.length,
        separatorBuilder: (context, index) => VerticalDivider(
          color: palette.border,
          width: AppSpacing.s16,
          indent: 8,
          endIndent: 8,
        ),
        itemBuilder: (context, index) {
          final item = indices[index];
          final isPos = item.changeAmount >= 0;

          final changeColor = isPos
              ? (isDark ? const Color(0xFF22C55E) : const Color(0xFF16A34A))
              : (isDark ? const Color(0xFFEF4444) : const Color(0xFFDC2626));

          final changeSign = isPos ? '+' : '';

          return InkWell(
            onTap: onSelectIndex != null ? () => onSelectIndex!(item) : null,
            borderRadius: AppRadius.smallAll,
            child: Padding(
              padding: const EdgeInsets.symmetric(
                horizontal: AppSpacing.s4,
                vertical: AppSpacing.s4,
              ),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    item.name,
                    style: theme.textTheme.labelSmall?.copyWith(
                      fontWeight: AppTypography.semiBold,
                      color: palette.textPrimary,
                    ),
                  ),
                  const SizedBox(width: AppSpacing.s8),
                  Text(
                    item.lastValue.toStringAsFixed(2),
                    style: AppTypography.financialNumber(
                      fontSize: 12,
                      fontWeight: AppTypography.medium,
                      color: palette.textPrimary,
                    ),
                  ),
                  const SizedBox(width: AppSpacing.s4),
                  Text(
                    '$changeSign${item.changeAmount.toStringAsFixed(2)} ($changeSign${item.changePercent.toStringAsFixed(2)}%)',
                    style: AppTypography.financialNumber(
                      fontSize: 11,
                      fontWeight: AppTypography.medium,
                      color: changeColor,
                    ),
                  ),
                ],
              ),
            ),
          );
        },
      ),
    );
  }
}
