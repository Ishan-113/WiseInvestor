import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../models/user_dashboard_models.dart';
import '../utils/inr_formatter.dart';

/// Compact market overview and watchlist preview marked clearly as demo data.
class MarketWatchlistSection extends StatelessWidget {
  const MarketWatchlistSection({
    super.key,
    required this.marketIndices,
    required this.watchlist,
    this.maxWatchlistItems = 4,
    this.onViewAll,
  });

  final List<MarketIndexItem> marketIndices;
  final List<WatchlistItem> watchlist;
  final int? maxWatchlistItems;
  final VoidCallback? onViewAll;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final visibleWatchlist = maxWatchlistItems == null
        ? watchlist
        : watchlist.take(maxWatchlistItems!).toList(growable: false);

    return AppCard(
      header: AppSectionHeader(
        title: 'Market Snapshot & Watchlist',
        subtitle:
            'Simulated benchmark & watchlist quotes (Demo Data — not live)',
        trailing: Wrap(
          spacing: AppSpacing.s8,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            const AppStatusBadge(
              label: 'Demo Quotes',
              variant: AppStatusVariant.neutral,
              semanticsLabel: 'Simulated market quotes for demonstration',
            ),
            if (onViewAll != null)
              AppButton(
                text: 'View all',
                variant: AppButtonVariant.text,
                size: AppButtonSize.small,
                onPressed: onViewAll,
              ),
          ],
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          if (marketIndices.isNotEmpty) ...[
            LayoutBuilder(
              builder: (context, constraints) {
                final columns = constraints.maxWidth >= 500 ? 3 : 1;
                const spacing = AppSpacing.s8;
                final itemWidth =
                    (constraints.maxWidth - spacing * (columns - 1)) / columns;

                return Wrap(
                  spacing: spacing,
                  runSpacing: spacing,
                  children: [
                    for (final index in marketIndices)
                      SizedBox(
                        width: itemWidth,
                        child: _MarketIndexTile(index: index),
                      ),
                  ],
                );
              },
            ),
            const SizedBox(height: AppSpacing.s16),
            const AppDivider(),
            const SizedBox(height: AppSpacing.s12),
          ],
          Row(
            children: [
              Expanded(
                child: Text(
                  'Watchlist Preview (Demo)',
                  style: theme.textTheme.labelMedium?.copyWith(
                    color: palette.textSecondary,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
              Text(
                'Simulated Price / 1D',
                style: theme.textTheme.labelSmall?.copyWith(
                  color: palette.textMuted,
                ),
              ),
            ],
          ),
          const SizedBox(height: AppSpacing.s8),
          if (visibleWatchlist.isEmpty)
            const AppEmptyState(
              title: 'Watchlist Empty',
              description: 'No sample instruments configured.',
              padding: EdgeInsets.symmetric(vertical: AppSpacing.s24),
            )
          else
            ListView.separated(
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              itemCount: visibleWatchlist.length,
              separatorBuilder: (context, index) => const AppDivider(),
              itemBuilder: (context, index) {
                return _WatchlistRow(item: visibleWatchlist[index]);
              },
            ),
        ],
      ),
    );
  }
}

class _MarketIndexTile extends StatelessWidget {
  const _MarketIndexTile({required this.index});

  final MarketIndexItem index;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final formattedValue = InrFormatter.format(
      index.value,
      includeSymbol: false,
    );
    final movementText =
        '${InrFormatter.format(index.changeAmount, includeSymbol: false, signed: true)} '
        '(${InrFormatter.formatPercent(index.changePercent)})';

    return Semantics(
      label:
          '${index.symbol} demo index: $formattedValue, daily movement $movementText',
      child: Container(
        padding: const EdgeInsets.all(AppSpacing.s12),
        decoration: BoxDecoration(
          color: palette.surfaceSubtle,
          borderRadius: AppRadius.mediumAll,
          border: Border.all(
            color: palette.border,
            width: AppBorderWidth.standard,
          ),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(
              index.symbol,
              style: theme.textTheme.labelMedium?.copyWith(
                color: palette.textPrimary,
                fontWeight: FontWeight.w700,
              ),
            ),
            const SizedBox(height: 2),
            Text(
              formattedValue,
              style: AppTypography.financialNumber(
                fontSize: 15,
                fontWeight: FontWeight.w600,
                color: palette.textPrimary,
              ),
            ),
            const SizedBox(height: 2),
            AppGainLossIndicator(
              text: InrFormatter.formatPercent(index.changePercent),
              direction: index.isPositive
                  ? AppGainLossDirection.positive
                  : AppGainLossDirection.negative,
              fontSize: 12,
            ),
          ],
        ),
      ),
    );
  }
}

class _WatchlistRow extends StatelessWidget {
  const _WatchlistRow({required this.item});

  final WatchlistItem item;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final priceStr = InrFormatter.format(item.price, includeSymbol: false);
    final movementText =
        '${InrFormatter.format(item.dayChangeAmount, signed: true)} (${InrFormatter.formatPercent(item.dayChangePercent)})';

    return Semantics(
      label:
          '${item.name}, symbol ${item.symbol}, demo price ${InrFormatter.format(item.price)}, '
          'daily change $movementText',
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: AppSpacing.s12),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.center,
          children: [
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    item.name,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: theme.textTheme.bodyMedium?.copyWith(
                      color: palette.textPrimary,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  const SizedBox(height: 2),
                  Text(
                    '${item.symbol} • ${item.exchange} • ${item.sector}',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: theme.textTheme.bodySmall?.copyWith(
                      color: palette.textSecondary,
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(width: AppSpacing.s12),
            Column(
              crossAxisAlignment: CrossAxisAlignment.end,
              mainAxisSize: MainAxisSize.min,
              children: [
                AppPriceDisplay(
                  price: priceStr,
                  currencySymbol: InrFormatter.symbol,
                  size: 14,
                  alignment: TextAlign.end,
                ),
                const SizedBox(height: 2),
                AppGainLossIndicator(
                  text: movementText,
                  direction: item.isPositive
                      ? AppGainLossDirection.positive
                      : AppGainLossDirection.negative,
                  fontSize: 12,
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
