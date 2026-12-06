import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_semantic_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../models/user_dashboard_models.dart';
import '../utils/inr_formatter.dart';

/// Focused portfolio summary with a dominant valuation and compact support metrics.
class PortfolioOverviewSection extends StatelessWidget {
  const PortfolioOverviewSection({
    super.key,
    required this.summary,
    this.onOpenBrokerPortfolio,
  });

  final PortfolioSummary summary;
  final VoidCallback? onOpenBrokerPortfolio;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;
    final semantic = isDark ? AppSemanticColors.dark : AppSemanticColors.light;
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

    return AppCard(
      padding: const EdgeInsets.all(AppSpacing.s16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  'Portfolio Overview',
                  style: theme.textTheme.titleMedium?.copyWith(
                    color: palette.textPrimary,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
              if (onOpenBrokerPortfolio != null)
                AppButton(
                  text: 'Holdings & Funds',
                  variant: AppButtonVariant.text,
                  size: AppButtonSize.small,
                  onPressed: onOpenBrokerPortfolio,
                ),
            ],
          ),
          const SizedBox(height: AppSpacing.s12),
          LayoutBuilder(
            builder: (context, constraints) {
              final valueSize = constraints.maxWidth < 460 ? 24.0 : 30.0;
              final metrics = <Widget>[
                _PortfolioMetric(
                  label: 'Available Funds',
                  value: summary.availableFunds == null
                      ? '—'
                      : InrFormatter.format(summary.availableFunds!),
                  palette: palette,
                ),
                _PortfolioMetric(
                  label: "Today's P&L",
                  value: dailyValue,
                  supportingValue: hasData && summary.hasDayChange
                      ? InrFormatter.formatPercent(summary.dayChangePercent)
                      : null,
                  valueColor: !hasData || !summary.hasDayChange
                      ? palette.textSecondary
                      : (summary.isDayPositive
                            ? semantic.positive
                            : semantic.negative),
                  palette: palette,
                ),
                _PortfolioMetric(
                  label: 'Overall P&L',
                  value: overallValue,
                  supportingValue: hasData
                      ? 'Return ${InrFormatter.formatPercent(summary.returnPercent)}'
                      : null,
                  valueColor: !hasData
                      ? palette.textSecondary
                      : (summary.isProfit
                            ? semantic.positive
                            : semantic.negative),
                  palette: palette,
                ),
              ];

              final columns = constraints.maxWidth >= 640 ? 3 : 2;
              const gap = AppSpacing.s12;
              final metricWidth =
                  (constraints.maxWidth - gap * (columns - 1)) / columns;

              return Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Container(
                    padding: const EdgeInsets.fromLTRB(
                      AppSpacing.s12,
                      AppSpacing.s12,
                      AppSpacing.s12,
                      AppSpacing.s8,
                    ),
                    decoration: BoxDecoration(
                      color: palette.surfaceSubtle,
                      border: Border.all(color: palette.border),
                      borderRadius: AppRadius.mediumAll,
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          'PORTFOLIO VALUE',
                          style: theme.textTheme.labelSmall?.copyWith(
                            color: palette.textSecondary,
                            letterSpacing: 0.6,
                            fontWeight: FontWeight.w700,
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
                            color: palette.textPrimary,
                          ),
                        ),
                        const SizedBox(height: AppSpacing.s4),
                        Text(
                          invested,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: theme.textTheme.labelSmall?.copyWith(
                            color: palette.textMuted,
                          ),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(height: AppSpacing.s12),
                  Wrap(
                    spacing: gap,
                    runSpacing: AppSpacing.s12,
                    children: [
                      for (final metric in metrics)
                        SizedBox(width: metricWidth, child: metric),
                    ],
                  ),
                ],
              );
            },
          ),
        ],
      ),
    );
  }
}

class _PortfolioMetric extends StatelessWidget {
  const _PortfolioMetric({
    required this.label,
    required this.value,
    required this.palette,
    this.supportingValue,
    this.valueColor,
  });

  final String label;
  final String value;
  final String? supportingValue;
  final Color? valueColor;
  final AppColorPalette palette;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          label,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: theme.textTheme.labelSmall?.copyWith(
            color: palette.textSecondary,
          ),
        ),
        const SizedBox(height: AppSpacing.s4),
        Text(
          value,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: AppTypography.financialNumber(
            fontSize: 17,
            fontWeight: FontWeight.w700,
            color: valueColor ?? palette.textPrimary,
          ),
        ),
        if (supportingValue != null) ...[
          const SizedBox(height: 2),
          Text(
            supportingValue!,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: theme.textTheme.labelSmall?.copyWith(
              color: palette.textMuted,
            ),
          ),
        ],
      ],
    );
  }
}
