import 'package:material_ui/material_ui.dart';

import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../models/user_dashboard_models.dart';
import '../utils/inr_formatter.dart';

/// Focused portfolio summary rendered as a single dark statement surface.
///
/// This is the visual anchor of the dashboard: one dominant valuation, a quiet
/// secondary line, and a compact KPI strip for funds and P&L. Nested cards and
/// duplicated chrome were intentionally removed to keep the block dense.
class PortfolioOverviewSection extends StatelessWidget {
  const PortfolioOverviewSection({
    super.key,
    required this.summary,
    this.onOpenBrokerPortfolio,
  });

  static const Color _heroText = Color(0xFFFFFFFF);
  static const Color _heroMuted = Color(0xFFC7D2E5);
  static const Color _heroSubtle = Color(0xFF98A6BE);
  static const Color _heroPositive = Color(0xFF4ADE80);
  static const Color _heroNegative = Color(0xFFF87171);
  static const Color _heroDivider = Color(0x24FFFFFF);

  final PortfolioSummary summary;
  final VoidCallback? onOpenBrokerPortfolio;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final hasData = summary.hasData;
    final value = hasData ? InrFormatter.format(summary.currentValue) : '—';
    final invested = hasData
        ? 'Invested ${InrFormatter.format(summary.totalInvested)}'
              '${summary.totalHoldingsCount > 0 ? ' · ${summary.totalHoldingsCount} holdings' : ''}'
        : 'Awaiting broker sync';
    final dailyValue = hasData && summary.hasDayChange
        ? InrFormatter.format(summary.dayChangeAmount, signed: true)
        : '—';
    final overallValue = hasData
        ? InrFormatter.format(summary.profitLoss, signed: true)
        : '—';

    return DecoratedBox(
      decoration: BoxDecoration(
        borderRadius: AppRadius.largeAll,
        border: Border.all(
          color: isDark ? AppColors.dark.borderStrong : const Color(0xFF2C4A7C),
          width: AppBorderWidth.standard,
        ),
        gradient: const LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: <Color>[Color(0xFF1E3A8A), AppColors.deepNavy],
        ),
        boxShadow: <BoxShadow>[
          BoxShadow(
            color: Colors.black.withValues(alpha: isDark ? 0.30 : 0.12),
            blurRadius: 18,
            offset: const Offset(0, 8),
          ),
        ],
      ),
      child: Padding(
        padding: AppDensity.heroPadding,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          mainAxisSize: MainAxisSize.min,
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(
                    'Portfolio Overview',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: theme.textTheme.titleMedium?.copyWith(
                      color: _heroText,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ),
                if (onOpenBrokerPortfolio != null)
                  TextButton(
                    onPressed: onOpenBrokerPortfolio,
                    style: TextButton.styleFrom(
                      foregroundColor: _heroMuted,
                      visualDensity: VisualDensity.compact,
                      tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                      minimumSize: const Size(0, 32),
                      padding: const EdgeInsets.symmetric(
                        horizontal: AppSpacing.s8,
                      ),
                      textStyle: theme.textTheme.labelMedium?.copyWith(
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                    child: const Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Text('Holdings & Funds'),
                        SizedBox(width: AppSpacing.s4),
                        Icon(Icons.arrow_forward_rounded, size: 14),
                      ],
                    ),
                  ),
              ],
            ),
            const SizedBox(height: AppSpacing.s12),
            LayoutBuilder(
              builder: (context, constraints) {
                final isCompact = constraints.maxWidth < 640;
                final valueSize = isCompact ? 28.0 : 34.0;

                final valueBlock = Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text(
                      'CURRENT PORTFOLIO VALUE',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: theme.textTheme.labelSmall?.copyWith(
                        color: _heroMuted,
                        fontWeight: FontWeight.w700,
                        letterSpacing: 0.8,
                      ),
                    ),
                    const SizedBox(height: AppSpacing.s4),
                    Text(
                      value,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: AppTypography.financialNumber(
                        fontSize: valueSize,
                        fontWeight: FontWeight.w700,
                        color: _heroText,
                      ),
                    ),
                    const SizedBox(height: AppSpacing.s4),
                    Row(
                      children: [
                        const Icon(
                          Icons.trending_up_rounded,
                          size: 14,
                          color: _heroSubtle,
                        ),
                        const SizedBox(width: AppSpacing.s4),
                        Expanded(
                          child: Text(
                            invested,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: theme.textTheme.labelMedium?.copyWith(
                              color: _heroMuted,
                              fontWeight: FontWeight.w500,
                            ),
                          ),
                        ),
                      ],
                    ),
                  ],
                );

                final metrics = <Widget>[
                  _HeroMetric(
                    label: 'Available Funds',
                    value: summary.availableFunds == null
                        ? '—'
                        : InrFormatter.format(summary.availableFunds!),
                    color: _heroText,
                    compact: isCompact,
                  ),
                  _HeroMetric(
                    label: "Today's P&L",
                    value: dailyValue,
                    supportingValue: hasData && summary.hasDayChange
                        ? InrFormatter.formatPercent(summary.dayChangePercent)
                        : null,
                    color: !hasData || !summary.hasDayChange
                        ? _heroMuted
                        : (summary.isDayPositive
                              ? _heroPositive
                              : _heroNegative),
                    compact: isCompact,
                  ),
                  _HeroMetric(
                    label: 'Overall P&L',
                    value: overallValue,
                    supportingValue: hasData
                        ? 'Return ${InrFormatter.formatPercent(summary.returnPercent)}'
                        : null,
                    color: !hasData
                        ? _heroMuted
                        : (summary.isProfit ? _heroPositive : _heroNegative),
                    compact: isCompact,
                  ),
                ];

                if (isCompact) {
                  return Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      valueBlock,
                      const SizedBox(height: AppSpacing.s12),
                      const Divider(color: _heroDivider, height: 1),
                      const SizedBox(height: AppSpacing.s12),
                      Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          for (
                            var index = 0;
                            index < metrics.length;
                            index++
                          ) ...[
                            if (index > 0)
                              const SizedBox(width: AppSpacing.s12),
                            Expanded(child: metrics[index]),
                          ],
                        ],
                      ),
                    ],
                  );
                }

                return Row(
                  crossAxisAlignment: CrossAxisAlignment.end,
                  children: [
                    Expanded(flex: 5, child: valueBlock),
                    const SizedBox(width: AppSpacing.s24),
                    Expanded(
                      flex: 6,
                      child: Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          for (
                            var index = 0;
                            index < metrics.length;
                            index++
                          ) ...[
                            if (index > 0)
                              const SizedBox(
                                height: 42,
                                child: VerticalDivider(
                                  color: _heroDivider,
                                  width: AppSpacing.s24,
                                ),
                              ),
                            Expanded(child: metrics[index]),
                          ],
                        ],
                      ),
                    ),
                  ],
                );
              },
            ),
          ],
        ),
      ),
    );
  }
}

class _HeroMetric extends StatelessWidget {
  const _HeroMetric({
    required this.label,
    required this.value,
    required this.color,
    required this.compact,
    this.supportingValue,
  });

  final String label;
  final String value;
  final String? supportingValue;
  final Color color;
  final bool compact;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(
          label,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: theme.textTheme.labelSmall?.copyWith(
            color: PortfolioOverviewSection._heroMuted,
            fontWeight: FontWeight.w600,
          ),
        ),
        const SizedBox(height: AppDensity.labelGap),
        FittedBox(
          fit: BoxFit.scaleDown,
          alignment: Alignment.centerLeft,
          child: Text(
            value,
            maxLines: 1,
            style: AppTypography.financialNumber(
              fontSize: compact ? 14 : 17,
              fontWeight: FontWeight.w700,
              color: color,
            ),
          ),
        ),
        if (supportingValue != null) ...[
          const SizedBox(height: AppSpacing.s2),
          Text(
            supportingValue!,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: theme.textTheme.labelSmall?.copyWith(
              color: PortfolioOverviewSection._heroSubtle,
            ),
          ),
        ],
      ],
    );
  }
}
