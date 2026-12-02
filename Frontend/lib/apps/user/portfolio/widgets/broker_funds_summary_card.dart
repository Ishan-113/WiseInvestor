import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../models/broker_portfolio_models.dart';

/// Displays simulated funds and margin balances scoped to a single
/// connected broker account.
class BrokerFundsSummaryCard extends StatelessWidget {
  const BrokerFundsSummaryCard({super.key, required this.funds});

  final BrokerFundsSummary funds;

  String _formatSyncTime(DateTime dt) {
    final hour = dt.hour.toString().padLeft(2, '0');
    final min = dt.minute.toString().padLeft(2, '0');
    return '${InrFormatter.formatDate(dt)}, $hour:$min';
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final metrics = <Widget>[
      _FundsMetricTile(
        palette: palette,
        label: 'Available Balance',
        value: InrFormatter.format(funds.availableBalance),
        supportingText: 'Demo ledger balance',
        semanticsLabel:
            'Available Balance (Demo): ${InrFormatter.format(funds.availableBalance)}',
      ),
      _FundsMetricTile(
        palette: palette,
        label: 'Used Margin',
        value: InrFormatter.format(funds.usedMargin),
        supportingText:
            '${(funds.utilizationRatio * 100).toStringAsFixed(1)}% utilized',
        semanticsLabel:
            'Used Margin (Demo): ${InrFormatter.format(funds.usedMargin)}',
      ),
      _FundsMetricTile(
        palette: palette,
        label: 'Available Margin',
        value: InrFormatter.format(funds.availableMargin),
        supportingText: 'Demo trading power',
        state: AppFinancialValueState.positive,
        semanticsLabel:
            'Available Margin (Demo): ${InrFormatter.format(funds.availableMargin)}',
      ),
      _FundsMetricTile(
        palette: palette,
        label: 'Collateral',
        value: InrFormatter.format(funds.collateral),
        supportingText: 'Simulated pledged margin',
        semanticsLabel:
            'Collateral (Demo): ${InrFormatter.format(funds.collateral)}',
      ),
    ];

    return AppCard(
      header: AppSectionHeader(
        title: 'Funds & Margin (Demo)',
        subtitle:
            '${funds.accountLabel} • Synced ${_formatSyncTime(funds.lastSyncedAt)}',
        trailing: const AppStatusBadge(
          label: 'Simulated Funds',
          variant: AppStatusVariant.info,
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          LayoutBuilder(
            builder: (context, constraints) {
              final maxWidth = constraints.maxWidth;
              final columns = maxWidth >= 880 ? 4 : (maxWidth >= 460 ? 2 : 1);
              const spacing = AppSpacing.s12;
              final itemWidth = (maxWidth - spacing * (columns - 1)) / columns;

              return Wrap(
                spacing: spacing,
                runSpacing: spacing,
                children: [
                  for (final tile in metrics)
                    SizedBox(width: itemWidth, child: tile),
                ],
              );
            },
          ),
          const SizedBox(height: AppSpacing.s16),
          Row(
            children: [
              Expanded(
                child: Text(
                  'Margin Utilization',
                  style: theme.textTheme.labelMedium?.copyWith(
                    color: palette.textSecondary,
                  ),
                ),
              ),
              Text(
                '${(funds.utilizationRatio * 100).toStringAsFixed(1)}%',
                style: theme.textTheme.labelMedium?.copyWith(
                  color: palette.textPrimary,
                  fontWeight: FontWeight.w600,
                ),
              ),
            ],
          ),
          const SizedBox(height: AppSpacing.s4),
          ClipRRect(
            borderRadius: BorderRadius.circular(3),
            child: LinearProgressIndicator(
              value: funds.utilizationRatio,
              minHeight: 6,
              backgroundColor: palette.surfaceMuted,
              valueColor: AlwaysStoppedAnimation<Color>(
                palette.interactivePrimary,
              ),
            ),
          ),
          const SizedBox(height: AppSpacing.s12),
          Container(
            padding: const EdgeInsets.all(AppSpacing.s12),
            decoration: BoxDecoration(
              color: palette.surfaceSubtle,
              borderRadius: AppRadius.mediumAll,
              border: Border.all(color: palette.border),
            ),
            child: Text(
              funds.supportsWithdrawableCashDistinction
                  ? 'DEMO DATA — Simulated broker funds snapshot.'
                  : 'DEMO DATA — NOT LIVE BROKER INFORMATION. Simulated ledger & margin snapshot only; balances shown do not imply withdrawable cash.',
              style: theme.textTheme.labelSmall?.copyWith(
                color: palette.textSecondary,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _FundsMetricTile extends StatelessWidget {
  const _FundsMetricTile({
    required this.palette,
    required this.label,
    required this.value,
    required this.supportingText,
    required this.semanticsLabel,
    this.state = AppFinancialValueState.normal,
  });

  final AppColorPalette palette;
  final String label;
  final String value;
  final String supportingText;
  final String semanticsLabel;
  final AppFinancialValueState state;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(AppSpacing.s12),
      decoration: BoxDecoration(
        color: palette.surfaceSubtle,
        borderRadius: AppRadius.mediumAll,
        border: Border.all(color: palette.border),
      ),
      child: FittedBox(
        fit: BoxFit.scaleDown,
        alignment: Alignment.centerLeft,
        child: AppFinancialValue(
          label: label,
          value: value,
          supportingText: supportingText,
          state: state,
          size: 18,
          semanticsLabel: semanticsLabel,
        ),
      ),
    );
  }
}
