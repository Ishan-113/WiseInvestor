import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../models/broker_portfolio_models.dart';

/// Displays funds and margin balances scoped to a single connected broker
/// account. Renders `—` when [BrokerFundsSummary.hasData] is false rather than
/// fabricating zero values.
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
    final isSimulated = funds.isSimulated;
    final hasData = funds.hasData;

    final balanceDisplay = InrFormatter.formatOrUnavailable(
      hasData ? funds.availableBalance : null,
    );
    final usedMarginDisplay = InrFormatter.formatOrUnavailable(
      hasData ? funds.usedMargin : null,
    );
    final availableMarginDisplay = InrFormatter.formatOrUnavailable(
      hasData ? funds.availableMargin : null,
    );
    final collateralDisplay = InrFormatter.formatOrUnavailable(
      hasData ? funds.collateral : null,
    );

    final metrics = <Widget>[
      _FundsMetricTile(
        palette: palette,
        label: 'Available Balance',
        value: balanceDisplay,
        supportingText: hasData
            ? (isSimulated ? 'Demo ledger balance' : 'Ledger balance')
            : 'Not available',
        semanticsLabel: isSimulated
            ? 'Available Balance (Demo): $balanceDisplay'
            : 'Available Balance: $balanceDisplay',
      ),
      _FundsMetricTile(
        palette: palette,
        label: 'Used Margin',
        value: usedMarginDisplay,
        supportingText: hasData
            ? '${(funds.utilizationRatio * 100).toStringAsFixed(1)}% utilized'
            : 'Not available',
        semanticsLabel: isSimulated
            ? 'Used Margin (Demo): $usedMarginDisplay'
            : 'Used Margin: $usedMarginDisplay',
      ),
      _FundsMetricTile(
        palette: palette,
        label: 'Available Margin',
        value: availableMarginDisplay,
        supportingText: hasData
            ? (isSimulated ? 'Demo trading power' : 'Available trading power')
            : 'Not available',
        state: hasData && funds.availableMargin > 0
            ? AppFinancialValueState.positive
            : AppFinancialValueState.normal,
        semanticsLabel: isSimulated
            ? 'Available Margin (Demo): $availableMarginDisplay'
            : 'Available Margin: $availableMarginDisplay',
      ),
      _FundsMetricTile(
        palette: palette,
        label: 'Collateral',
        value: collateralDisplay,
        supportingText: hasData
            ? (isSimulated ? 'Simulated pledged margin' : 'Pledged collateral')
            : 'Not available',
        semanticsLabel: isSimulated
            ? 'Collateral (Demo): $collateralDisplay'
            : 'Collateral: $collateralDisplay',
      ),
    ];

    return AppCard(
      header: AppSectionHeader(
        title: isSimulated ? 'Funds & Margin (Demo)' : 'Funds & Margin',
        subtitle: hasData
            ? '${funds.accountLabel} • Synced ${_formatSyncTime(funds.lastSyncedAt)}'
            : '${funds.accountLabel} • Funds unavailable',
        trailing: AppStatusBadge(
          label: isSimulated
              ? 'Simulated Funds'
              : (hasData ? 'Broker Funds' : 'Unavailable'),
          variant: isSimulated
              ? AppStatusVariant.info
              : (hasData ? AppStatusVariant.success : AppStatusVariant.neutral),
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
                hasData
                    ? '${(funds.utilizationRatio * 100).toStringAsFixed(1)}%'
                    : '—',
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
              value: hasData ? funds.utilizationRatio : 0.0,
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
              isSimulated
                  ? (funds.supportsWithdrawableCashDistinction
                        ? 'DEMO DATA — Simulated broker funds snapshot.'
                        : 'DEMO DATA — NOT LIVE BROKER INFORMATION. Simulated ledger & margin snapshot only; balances shown do not imply withdrawable cash.')
                  : (!hasData
                        ? 'Funds and margin figures are currently unavailable from this broker account.'
                        : (funds.supportsWithdrawableCashDistinction
                              ? 'Ledger and withdrawable cash snapshot returned by the broker.'
                              : 'Broker ledger & margin snapshot; withdrawable cash split is not separately exposed by the backend.')),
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
