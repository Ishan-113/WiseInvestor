import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../models/user_dashboard_models.dart';
import '../utils/inr_formatter.dart';

/// Compact market overview and watchlist preview for the dashboard.
class MarketWatchlistSection extends StatelessWidget {
  const MarketWatchlistSection({
    super.key,
    required this.marketIndices,
    required this.watchlist,
    this.maxWatchlistItems = 4,
    this.isWatchlistLoading = false,
    this.watchlistErrorMessage,
    this.onRetryWatchlist,
    this.onViewAll,
    this.onOpenMarkets,
    this.onSelectSymbol,
  });

  final List<MarketIndexItem> marketIndices;
  final List<WatchlistItem> watchlist;
  final int? maxWatchlistItems;
  final bool isWatchlistLoading;
  final String? watchlistErrorMessage;
  final VoidCallback? onRetryWatchlist;
  final VoidCallback? onViewAll;
  final VoidCallback? onOpenMarkets;
  final ValueChanged<String>? onSelectSymbol;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final visibleWatchlist = maxWatchlistItems == null
        ? watchlist
        : watchlist.take(maxWatchlistItems!).toList(growable: false);

    return AppCard(
      header: LayoutBuilder(
        builder: (context, constraints) {
          final actions = Wrap(
            spacing: AppSpacing.s4,
            runSpacing: AppSpacing.s4,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              if (onOpenMarkets != null)
                TextButton(
                  onPressed: onOpenMarkets,
                  style: TextButton.styleFrom(
                    visualDensity: VisualDensity.compact,
                    tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                    padding: const EdgeInsets.symmetric(
                      horizontal: AppSpacing.s4,
                    ),
                  ),
                  child: const Text('Market'),
                ),
              if (onViewAll != null)
                TextButton(
                  onPressed: onViewAll,
                  style: TextButton.styleFrom(
                    visualDensity: VisualDensity.compact,
                    tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                    padding: const EdgeInsets.symmetric(
                      horizontal: AppSpacing.s4,
                    ),
                  ),
                  child: const Text('View all'),
                ),
            ],
          );
          final title = Text(
            'Market Snapshot & Watchlist',
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: theme.textTheme.titleSmall?.copyWith(
              color: palette.textPrimary,
              fontWeight: FontWeight.w700,
            ),
          );

          if (constraints.maxWidth < 1000) {
            return Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                title,
                const SizedBox(height: AppSpacing.s4),
                actions,
              ],
            );
          }

          return Row(
            children: [
              Expanded(child: title),
              actions,
            ],
          );
        },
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
                        child: _MarketIndexTile(
                          index: index,
                          onTap: onSelectSymbol != null
                              ? () => onSelectSymbol!(index.symbol)
                              : null,
                        ),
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
                  'Watchlist Preview',
                  style: theme.textTheme.labelMedium?.copyWith(
                    color: palette.textSecondary,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
              Text(
                'Price / 1D',
                style: theme.textTheme.labelSmall?.copyWith(
                  color: palette.textMuted,
                ),
              ),
            ],
          ),
          const SizedBox(height: AppSpacing.s8),
          if (isWatchlistLoading) ...[
            const LinearProgressIndicator(minHeight: 2),
            const SizedBox(height: AppSpacing.s8),
          ],
          if (watchlistErrorMessage != null) ...[
            AppFeedbackBanner(
              title: 'Watchlist Sync Error',
              message: watchlistErrorMessage!,
              variant: AppFeedbackVariant.warning,
              action: onRetryWatchlist == null
                  ? null
                  : AppButton(
                      text: 'Retry',
                      variant: AppButtonVariant.outlined,
                      size: AppButtonSize.small,
                      onPressed: onRetryWatchlist,
                    ),
            ),
            const SizedBox(height: AppSpacing.s8),
          ],
          if (visibleWatchlist.isEmpty && isWatchlistLoading)
            const Padding(
              padding: EdgeInsets.symmetric(vertical: AppSpacing.s24),
              child: Center(
                child: AppLoadingIndicator(message: 'Loading watchlist...'),
              ),
            )
          else if (visibleWatchlist.isEmpty && watchlistErrorMessage != null)
            const SizedBox.shrink()
          else if (visibleWatchlist.isEmpty)
            const AppEmptyState(
              icon: Icon(Icons.bookmark_border_rounded),
              title: 'Watchlist Empty',
              description: 'No watchlist instruments selected. Browse Market to add instruments.',
              padding: EdgeInsets.symmetric(vertical: AppSpacing.s24),
            )
          else
            ListView.separated(
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              itemCount: visibleWatchlist.length,
              separatorBuilder: (context, index) => const AppDivider(),
              itemBuilder: (context, index) {
                final item = visibleWatchlist[index];
                return _WatchlistRow(
                  item: item,
                  onTap: onSelectSymbol != null
                      ? () => onSelectSymbol!(item.symbol)
                      : null,
                );
              },
            ),
        ],
      ),
    );
  }
}

class _MarketIndexTile extends StatelessWidget {
  const _MarketIndexTile({required this.index, this.onTap});

  final MarketIndexItem index;
  final VoidCallback? onTap;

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
      button: onTap != null,
      label:
          '${index.symbol} simulated index: $formattedValue, daily movement $movementText',
      child: Material(
        color: palette.surfaceSubtle,
        shape: RoundedRectangleBorder(
          borderRadius: AppRadius.mediumAll,
          side: BorderSide(
            color: palette.border,
            width: AppBorderWidth.standard,
          ),
        ),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.all(AppSpacing.s12),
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
        ),
      ),
    );
  }
}

class _WatchlistRow extends StatelessWidget {
  const _WatchlistRow({required this.item, this.onTap});

  final WatchlistItem item;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final priceStr = InrFormatter.format(item.price, includeSymbol: false);
    final movementText =
        '${InrFormatter.format(item.dayChangeAmount, signed: true)} (${InrFormatter.formatPercent(item.dayChangePercent)})';

    final row = Padding(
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
              if (item.hasQuote) ...[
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
              ] else ...[
                Text(
                  InrFormatter.formatOrUnavailable(null),
                  style: AppTypography.financialNumber(
                    fontSize: 14,
                    fontWeight: FontWeight.w600,
                    color: palette.textPrimary,
                  ),
                ),
                const SizedBox(height: 2),
                Text(
                  'Quote unavailable',
                  style: theme.textTheme.labelSmall?.copyWith(
                    color: palette.textSecondary,
                  ),
                ),
              ],
            ],
          ),
        ],
      ),
    );

    return Semantics(
      button: onTap != null,
      label: item.hasQuote
          ? '${item.name}, symbol ${item.symbol}, price ${InrFormatter.format(item.price)}, '
                'daily change $movementText'
          : '${item.name}, symbol ${item.symbol}, quote unavailable',
      child: onTap == null
          ? row
          : InkWell(onTap: onTap, borderRadius: AppRadius.smallAll, child: row),
    );
  }
}
