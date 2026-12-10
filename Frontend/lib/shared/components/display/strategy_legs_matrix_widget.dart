import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_spacing.dart';
import '../../themes/app_typography.dart';
import '../display/app_status_badge.dart';

/// Representation of a single strategy leg row in [AppStrategyLegsMatrix].
class AppStrategyLegData {
  const AppStrategyLegData({
    required this.legNumber,
    required this.transactionType,
    required this.tradingSymbol,
    required this.productType,
    required this.recommendedQuantity,
    this.isEquity = false,
    this.entryPriceMin,
    this.entryPriceMax,
    this.targetPrice,
    this.stopLossPrice,
    this.legStatus,
    this.notes,
  });

  final int legNumber;

  /// E.g. "BUY" or "SELL".
  final String transactionType;

  /// E.g. "NIFTY26NOV24500CE".
  final String tradingSymbol;

  /// E.g. "MIS", "NRML", "CNC".
  final String productType;

  /// Recommended quantity or lots.
  final int recommendedQuantity;

  final bool isEquity;
  final String? entryPriceMin;
  final String? entryPriceMax;
  final String? targetPrice;
  final String? stopLossPrice;
  final String? legStatus;
  final String? notes;
}

/// Reusable multi-leg options & futures strategy matrix table.
class AppStrategyLegsMatrix extends StatelessWidget {
  const AppStrategyLegsMatrix({
    super.key,
    required this.legs,
    this.showExtendedMetrics = true,
    this.title = 'Strategy Legs Breakdown',
  });

  final List<AppStrategyLegData> legs;
  final bool showExtendedMetrics;
  final String title;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    if (legs.isEmpty) {
      return Container(
        padding: const EdgeInsets.all(AppSpacing.s16),
        decoration: BoxDecoration(
          color: palette.surfaceSubtle,
          borderRadius: AppRadius.mediumAll,
          border: Border.all(color: palette.border),
        ),
        child: Text(
          'No strategy legs defined for this recommendation.',
          style: theme.textTheme.bodyMedium?.copyWith(
            color: palette.textMuted,
          ),
        ),
      );
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        if (title.isNotEmpty) ...[
          Text(
            title,
            style: theme.textTheme.titleSmall?.copyWith(
              fontWeight: AppTypography.semiBold,
              color: palette.textPrimary,
            ),
          ),
          const SizedBox(height: AppSpacing.s8),
        ],
        Container(
          decoration: BoxDecoration(
            color: palette.surface,
            borderRadius: AppRadius.mediumAll,
            border: Border.all(color: palette.border),
          ),
          clipBehavior: Clip.antiAlias,
          child: ListView.separated(
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            itemCount: legs.length,
            separatorBuilder: (context, index) => Divider(
              color: palette.border,
              height: 1,
            ),
            itemBuilder: (context, index) {
              final leg = legs[index];
              final isBuy = leg.transactionType.toUpperCase() == 'BUY';

              final actionColor = isBuy
                  ? (isDark ? const Color(0xFF22C55E) : const Color(0xFF16A34A))
                  : (isDark ? const Color(0xFFEF4444) : const Color(0xFFDC2626));

              final actionBg = isBuy
                  ? (isDark ? const Color(0xFF14532D) : const Color(0xFFDCFCE7))
                  : (isDark ? const Color(0xFF7F1D1D) : const Color(0xFFFEE2E2));

              return Padding(
                padding: const EdgeInsets.all(AppSpacing.s12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Container(
                          padding: const EdgeInsets.symmetric(
                            horizontal: AppSpacing.s8,
                            vertical: AppSpacing.s4,
                          ),
                          decoration: BoxDecoration(
                            color: actionBg,
                            borderRadius: AppRadius.smallAll,
                          ),
                          child: Text(
                            leg.transactionType.toUpperCase(),
                            style: theme.textTheme.labelSmall?.copyWith(
                              color: actionColor,
                              fontWeight: AppTypography.bold,
                            ),
                          ),
                        ),
                        const SizedBox(width: AppSpacing.s8),
                        Expanded(
                          child: Text(
                            leg.tradingSymbol,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: AppTypography.financialNumber(
                              fontSize: 14,
                              fontWeight: AppTypography.semiBold,
                              color: palette.textPrimary,
                            ),
                          ),
                        ),
                        const SizedBox(width: AppSpacing.s8),
                        Text(
                          leg.isEquity
                              ? 'Qty ${leg.recommendedQuantity}'
                              : '${leg.recommendedQuantity} Lot${leg.recommendedQuantity > 1 ? 's' : ''}',
                          style: AppTypography.financialNumber(
                            fontSize: 13,
                            fontWeight: AppTypography.medium,
                            color: palette.textSecondary,
                          ),
                        ),
                        if (leg.legStatus != null && leg.legStatus!.isNotEmpty) ...[
                          const SizedBox(width: AppSpacing.s8),
                          _buildLegStatusBadge(leg.legStatus!),
                        ],
                      ],
                    ),
                    if (showExtendedMetrics &&
                        (leg.entryPriceMin != null ||
                            leg.targetPrice != null ||
                            leg.stopLossPrice != null)) ...[
                      const SizedBox(height: AppSpacing.s8),
                      Row(
                        children: [
                          if (leg.entryPriceMin != null)
                            Expanded(
                              child: _MetricPill(
                                label: 'Entry Zone',
                                value: leg.entryPriceMax != null
                                    ? '₹${leg.entryPriceMin} - ₹${leg.entryPriceMax}'
                                    : '₹${leg.entryPriceMin}',
                              ),
                            ),
                          if (leg.targetPrice != null)
                            Expanded(
                              child: _MetricPill(
                                label: 'Target Point',
                                value: '${leg.targetPrice}',
                                valueColor: isDark
                                    ? const Color(0xFF22C55E)
                                    : const Color(0xFF16A34A),
                              ),
                            ),
                          if (leg.stopLossPrice != null)
                            Expanded(
                              child: _MetricPill(
                                label: 'Stop-Loss Point',
                                value: '${leg.stopLossPrice}',
                                valueColor: isDark
                                    ? const Color(0xFFEF4444)
                                    : const Color(0xFFDC2626),
                              ),
                            ),
                        ],
                      ),
                    ],
                  ],
                ),
              );
            },
          ),
        ),
      ],
    );
  }

  Widget _buildLegStatusBadge(String rawStatus) {
    final upper = rawStatus.trim().toUpperCase();
    return switch (upper) {
      'ACTIVE' => AppStatusBadge(
        label: rawStatus,
        variant: AppStatusVariant.success,
        icon: const Icon(Icons.check_circle_outline_rounded),
      ),
      'CANCELLED' || 'CANCELED' || 'REJECTED' => AppStatusBadge(
        label: rawStatus,
        variant: AppStatusVariant.danger,
        icon: const Icon(Icons.cancel_outlined),
      ),
      'CLOSED' || 'COMPLETED' || 'FILLED' => AppStatusBadge(
        label: rawStatus,
        variant: AppStatusVariant.info,
        icon: const Icon(Icons.task_alt_rounded),
      ),
      'PAUSED' || 'PENDING' => AppStatusBadge(
        label: rawStatus,
        variant: AppStatusVariant.warning,
        icon: const Icon(Icons.hourglass_empty_rounded),
      ),
      _ => AppStatusBadge(
        label: rawStatus,
        variant: AppStatusVariant.neutral,
        icon: const Icon(Icons.schedule_outlined),
      ),
    };
  }
}

class _MetricPill extends StatelessWidget {
  const _MetricPill({
    required this.label,
    required this.value,
    this.valueColor,
  });

  final String label;
  final String value;
  final Color? valueColor;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          label,
          style: theme.textTheme.labelSmall?.copyWith(
            color: palette.textMuted,
            fontSize: 10,
          ),
        ),
        Text(
          value,
          style: AppTypography.financialNumber(
            fontSize: 12,
            fontWeight: AppTypography.medium,
            color: valueColor ?? palette.textPrimary,
          ),
        ),
      ],
    );
  }
}
