import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_semantic_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../models/user_dashboard_models.dart';
import '../utils/inr_formatter.dart';

/// Dashboard section displaying synced broker positions (`My Positions`).
class MyPositionsSection extends StatelessWidget {
  const MyPositionsSection({
    super.key,
    required this.positions,
    required this.connectedBrokerCount,
    this.onOpenBrokers,
    this.onOpenPortfolio,
  });

  final List<DashboardPositionItem> positions;
  final int connectedBrokerCount;
  final VoidCallback? onOpenBrokers;
  final VoidCallback? onOpenPortfolio;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;
    final semantic = isDark ? AppSemanticColors.dark : AppSemanticColors.light;

    final visible = positions.take(5).toList(growable: false);

    return AppCard(
      header: AppSectionHeader(
        title: 'My Positions',
        subtitle: 'Synced positions across connected broker accounts',
        trailing: onOpenPortfolio == null
            ? null
            : AppButton(
                text: 'View Portfolio',
                variant: AppButtonVariant.text,
                size: AppButtonSize.small,
                onPressed: onOpenPortfolio,
              ),
      ),
      child: visible.isEmpty
          ? AppEmptyState(
              icon: const Icon(Icons.account_balance_wallet_outlined),
              title: connectedBrokerCount > 0
                  ? 'No Open Positions'
                  : 'No Broker Connected',
              description: connectedBrokerCount > 0
                  ? 'Positions synced from your connected broker account will appear here.'
                  : 'Connect a broker account (optional) to view synced holdings and positions.',
              padding: const EdgeInsets.symmetric(vertical: AppSpacing.s16),
              action: connectedBrokerCount == 0 && onOpenBrokers != null
                  ? AppButton(
                      text: 'Connect Broker',
                      variant: AppButtonVariant.outlined,
                      size: AppButtonSize.small,
                      onPressed: onOpenBrokers,
                    )
                  : null,
            )
          : ListView.separated(
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              itemCount: visible.length,
              separatorBuilder: (_, _) => const AppDivider(),
              itemBuilder: (context, index) {
                final pos = visible[index];
                final pnl = pos.totalPnl;
                return Padding(
                  padding: const EdgeInsets.symmetric(vertical: AppSpacing.s8),
                  child: Row(
                    children: [
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Wrap(
                              spacing: AppSpacing.s8,
                              runSpacing: AppSpacing.s4,
                              crossAxisAlignment: WrapCrossAlignment.center,
                              children: [
                                Text(
                                  pos.tradingSymbol,
                                  style: theme.textTheme.bodyMedium?.copyWith(
                                    color: palette.textPrimary,
                                    fontWeight: FontWeight.w600,
                                  ),
                                ),
                                AppStatusBadge(
                                  label: pos.productType,
                                  variant: AppStatusVariant.neutral,
                                ),
                                if (pos.brokerCode != null)
                                  AppStatusBadge(
                                    label: pos.brokerCode!,
                                    variant: AppStatusVariant.info,
                                  ),
                              ],
                            ),
                            const SizedBox(height: 2),
                            Text(
                              'Net Qty: ${pos.netQuantity} • Avg ${InrFormatter.format(pos.averagePrice)} • LTP ${InrFormatter.format(pos.lastMarketPrice)}',
                              style: theme.textTheme.bodySmall?.copyWith(
                                color: palette.textSecondary,
                              ),
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(width: AppSpacing.s12),
                      Text(
                        InrFormatter.format(pnl, signed: true),
                        style: AppTypography.financialNumber(
                          fontSize: 14,
                          fontWeight: FontWeight.w600,
                          color: pnl >= 0
                              ? semantic.positive
                              : semantic.negative,
                        ),
                      ),
                    ],
                  ),
                );
              },
            ),
    );
  }
}
