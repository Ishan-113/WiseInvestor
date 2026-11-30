import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../models/user_dashboard_models.dart';
import '../utils/inr_formatter.dart';

/// Portfolio summary metrics section showing Total Invested, Current Value,
/// Overall Profit/Loss, and Overall Return Percentage in INR.
class PortfolioOverviewSection extends StatelessWidget {
  const PortfolioOverviewSection({super.key, required this.summary});

  final PortfolioSummary summary;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final cards = <Widget>[
      AppCard(
        child: FittedBox(
          fit: BoxFit.scaleDown,
          alignment: Alignment.centerLeft,
          child: AppFinancialValue(
            label: 'Total Invested',
            value: InrFormatter.format(summary.totalInvested),
            supportingText:
                'Cost basis • ${summary.totalHoldingsCount} active holdings',
            size: 20,
            semanticsLabel:
                'Total Invested: ${InrFormatter.format(summary.totalInvested)}',
          ),
        ),
      ),
      AppCard(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          children: [
            FittedBox(
              fit: BoxFit.scaleDown,
              alignment: Alignment.centerLeft,
              child: AppFinancialValue(
                label: 'Current Value',
                value: InrFormatter.format(summary.currentValue),
                size: 20,
                semanticsLabel:
                    'Current Portfolio Value: ${InrFormatter.format(summary.currentValue)}',
              ),
            ),
            const SizedBox(height: AppSpacing.s4),
            FittedBox(
              fit: BoxFit.scaleDown,
              alignment: Alignment.centerLeft,
              child: AppGainLossIndicator(
                text:
                    '1D ${InrFormatter.format(summary.dayChangeAmount, signed: true)} (${InrFormatter.formatPercent(summary.dayChangePercent)})',
                direction: summary.isDayPositive
                    ? AppGainLossDirection.positive
                    : AppGainLossDirection.negative,
                fontSize: 12,
                semanticsLabel:
                    '1-day change: ${InrFormatter.format(summary.dayChangeAmount, signed: true)}, ${InrFormatter.formatPercent(summary.dayChangePercent)}',
              ),
            ),
          ],
        ),
      ),
      AppCard(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          children: [
            FittedBox(
              fit: BoxFit.scaleDown,
              alignment: Alignment.centerLeft,
              child: AppFinancialValue(
                label: 'Overall Profit / Loss',
                value: InrFormatter.format(summary.profitLoss, signed: true),
                state: summary.isProfit
                    ? AppFinancialValueState.positive
                    : AppFinancialValueState.negative,
                size: 20,
                semanticsLabel:
                    'Overall Profit or Loss: ${InrFormatter.format(summary.profitLoss, signed: true)}',
              ),
            ),
            const SizedBox(height: AppSpacing.s4),
            FittedBox(
              fit: BoxFit.scaleDown,
              alignment: Alignment.centerLeft,
              child: AppGainLossIndicator(
                text: summary.isProfit
                    ? 'Net Unrealized Gain'
                    : 'Net Unrealized Loss',
                direction: summary.isProfit
                    ? AppGainLossDirection.positive
                    : AppGainLossDirection.negative,
                fontSize: 12,
              ),
            ),
          ],
        ),
      ),
      AppCard(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          children: [
            FittedBox(
              fit: BoxFit.scaleDown,
              alignment: Alignment.centerLeft,
              child: AppPercentageDisplay(
                label: 'Overall Return',
                percentage: summary.returnPercent.abs().toStringAsFixed(2),
                isPositive: summary.isProfit,
                size: 20,
                semanticsLabel:
                    'Overall Return Percentage: ${InrFormatter.formatPercent(summary.returnPercent)}',
              ),
            ),
            const SizedBox(height: AppSpacing.s4),
            Text(
              'Cumulative demo return',
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: theme.textTheme.labelSmall?.copyWith(
                color: palette.textSecondary,
              ),
            ),
          ],
        ),
      ),
    ];

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        const AppSectionHeader(
          title: 'Portfolio Overview',
          subtitle:
              'Demonstration portfolio valuation and cumulative returns in INR',
        ),
        const SizedBox(height: AppSpacing.s12),
        LayoutBuilder(
          builder: (context, constraints) {
            final maxWidth = constraints.maxWidth;
            final columns = maxWidth >= 1040 ? 4 : (maxWidth >= 460 ? 2 : 1);
            const spacing = AppSpacing.s12;
            final itemWidth = (maxWidth - spacing * (columns - 1)) / columns;

            return Wrap(
              spacing: spacing,
              runSpacing: spacing,
              children: [
                for (final card in cards)
                  SizedBox(width: itemWidth, child: card),
              ],
            );
          },
        ),
      ],
    );
  }
}
