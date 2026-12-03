import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../models/user_dashboard_models.dart';
import '../utils/inr_formatter.dart';

/// Portfolio summary metrics section showing Portfolio Value, Available Funds,
/// Daily P&L, and Overall P&L in INR.
///
/// Displays `—` / honest empty states when genuine values are unavailable,
/// and displays `₹0.00` only when confirmed by real backend data.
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

    final hasData = summary.hasData;
    final currentText = hasData
        ? InrFormatter.format(summary.currentValue)
        : '—';
    final fundsText = summary.availableFunds != null
        ? InrFormatter.format(summary.availableFunds!)
        : '—';
    final dailyPnlText = hasData && summary.hasDayChange
        ? InrFormatter.format(summary.dayChangeAmount, signed: true)
        : '—';
    final overallPnlText = hasData
        ? InrFormatter.format(summary.profitLoss, signed: true)
        : '—';

    final String valueSupport;
    if (!hasData) {
      valueSupport = 'Connect a broker to view portfolio valuation';
    } else if (summary.totalHoldingsCount == 0) {
      valueSupport = 'Invested: ${InrFormatter.format(summary.totalInvested)}';
    } else {
      valueSupport =
          'Invested ${InrFormatter.format(summary.totalInvested)} • ${summary.totalHoldingsCount} holdings';
    }

    final String fundsSupport;
    if (summary.availableFunds != null) {
      fundsSupport = 'Across connected broker account(s)';
    } else if (summary.connectedBrokerCount > 0) {
      fundsSupport = 'Sync broker funds to view margin';
    } else {
      fundsSupport = 'Connect a broker to view funds';
    }

    final String overallSubtitle;
    if (!hasData) {
      overallSubtitle = 'Not available until broker sync';
    } else if (summary.realizedPnl != null || summary.unrealizedPnl != null) {
      overallSubtitle =
          'Return ${InrFormatter.formatPercent(summary.returnPercent)} • Realized ${InrFormatter.format(summary.realizedPnl ?? 0)}';
    } else {
      overallSubtitle =
          'Cumulative return ${InrFormatter.formatPercent(summary.returnPercent)}';
    }

    final cards = <Widget>[
      AppCard(
        child: FittedBox(
          fit: BoxFit.scaleDown,
          alignment: Alignment.centerLeft,
          child: AppFinancialValue(
            label: 'Portfolio Value',
            value: currentText,
            supportingText: valueSupport,
            size: 20,
            semanticsLabel: 'Portfolio Value: $currentText',
          ),
        ),
      ),
      AppCard(
        child: FittedBox(
          fit: BoxFit.scaleDown,
          alignment: Alignment.centerLeft,
          child: AppFinancialValue(
            label: 'Available Funds',
            value: fundsText,
            supportingText: fundsSupport,
            size: 20,
            semanticsLabel: 'Available Funds: $fundsText',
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
                label: 'Daily P&L',
                value: dailyPnlText,
                state: !(hasData && summary.hasDayChange)
                    ? AppFinancialValueState.normal
                    : (summary.isDayPositive
                          ? AppFinancialValueState.positive
                          : AppFinancialValueState.negative),
                size: 20,
                semanticsLabel: 'Daily P&L: $dailyPnlText',
              ),
            ),
            const SizedBox(height: AppSpacing.s4),
            if (hasData && summary.hasDayChange)
              FittedBox(
                fit: BoxFit.scaleDown,
                alignment: Alignment.centerLeft,
                child: AppGainLossIndicator(
                  text: InrFormatter.formatPercent(summary.dayChangePercent),
                  direction: summary.isDayPositive
                      ? AppGainLossDirection.positive
                      : AppGainLossDirection.negative,
                  fontSize: 12,
                ),
              )
            else
              Text(
                hasData
                    ? 'Daily P&L not provided by backend'
                    : 'Not available until broker sync',
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: theme.textTheme.labelSmall?.copyWith(
                  color: palette.textSecondary,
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
                label: 'Overall P&L',
                value: overallPnlText,
                state: !hasData
                    ? AppFinancialValueState.normal
                    : (summary.isProfit
                          ? AppFinancialValueState.positive
                          : AppFinancialValueState.negative),
                size: 20,
                semanticsLabel: 'Overall P&L: $overallPnlText',
              ),
            ),
            const SizedBox(height: AppSpacing.s4),
            Text(
              overallSubtitle,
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
        AppSectionHeader(
          title: 'Portfolio Overview',
          subtitle: 'Portfolio valuation, available funds, and P&L in INR',
          trailing: onOpenBrokerPortfolio == null
              ? null
              : AppButton(
                  text: 'Holdings & Funds',
                  variant: AppButtonVariant.text,
                  size: AppButtonSize.small,
                  onPressed: onOpenBrokerPortfolio,
                ),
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
