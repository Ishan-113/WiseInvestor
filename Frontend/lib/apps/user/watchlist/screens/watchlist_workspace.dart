import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../../markets/data/market_repository.dart';
import '../../markets/models/market_models.dart';
import '../../trading/models/trading_models.dart';
import '../data/watchlist_repository.dart';

enum _WatchlistSort {
  custom('Added Order'),
  gainers('Top Gainers'),
  losers('Top Losers'),
  alphabetical('Symbol A-Z');

  const _WatchlistSort(this.label);

  final String label;
}

/// Personal Watchlist workspace (strictly independent of broker holdings).
class WatchlistWorkspace extends StatefulWidget {
  const WatchlistWorkspace({
    super.key,
    required this.watchlistRepository,
    required this.marketRepository,
    required this.onOpenInstrument,
    required this.onOpenMarkets,
    this.onStartTrade,
  });

  final WatchlistRepository watchlistRepository;
  final MarketRepository marketRepository;
  final ValueChanged<MarketInstrument> onOpenInstrument;
  final VoidCallback onOpenMarkets;
  final void Function(MarketInstrument instrument, TradeSide side)?
  onStartTrade;

  @override
  State<WatchlistWorkspace> createState() => _WatchlistWorkspaceState();
}

class _WatchlistWorkspaceState extends State<WatchlistWorkspace> {
  final TextEditingController _searchController = TextEditingController();
  String _query = '';
  _WatchlistSort _sort = _WatchlistSort.custom;

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  Future<void> _showQuickAddDialog(BuildContext context) async {
    final allInstruments = widget.marketRepository.getAllInstruments();
    var dialogQuery = '';

    await showDialog<void>(
      context: context,
      builder: (dialogContext) {
        return StatefulBuilder(
          builder: (context, setDialogState) {
            final matches = allInstruments
                .where((inst) {
                  if (dialogQuery.trim().isEmpty) return true;
                  final q = dialogQuery.trim().toLowerCase();
                  return inst.tradingSymbol.toLowerCase().contains(q) ||
                      inst.name.toLowerCase().contains(q);
                })
                .toList(growable: false);

            final dialogWidth = (MediaQuery.sizeOf(context).width - 80).clamp(
              240.0,
              420.0,
            );
            return AlertDialog(
              title: const Text('Add Instrument to Watchlist'),
              content: SizedBox(
                width: dialogWidth,
                height: 300,
                child: Column(
                  children: [
                    AppSearchTextField(
                      hintText: 'Filter instruments...',
                      onChanged: (v) => setDialogState(() => dialogQuery = v),
                      onCleared: () => setDialogState(() => dialogQuery = ''),
                    ),
                    const SizedBox(height: AppSpacing.s12),
                    Expanded(
                      child: ListenableBuilder(
                        listenable: widget.watchlistRepository,
                        builder: (context, _) {
                          final theme = Theme.of(context);
                          final isDark = theme.brightness == Brightness.dark;
                          final palette = isDark
                              ? AppColors.dark
                              : AppColors.light;

                          return matches.isEmpty
                              ? const Center(
                                  child: AppEmptyState(
                                    icon: Icon(Icons.search_off_rounded),
                                    title: 'No Matching Instruments',
                                    description:
                                        'Try another symbol or company name.',
                                  ),
                                )
                              : ListView.separated(
                                  itemCount: matches.length,
                                  separatorBuilder: (_, _) =>
                                      const AppDivider(),
                                  itemBuilder: (context, index) {
                                    final inst = matches[index];
                                    final watched = widget.watchlistRepository
                                        .isWatched(inst.tradingSymbol);
                                    return Padding(
                                      padding: const EdgeInsets.symmetric(
                                        vertical: AppSpacing.s8,
                                      ),
                                      child: Row(
                                        children: [
                                          Expanded(
                                            child: Column(
                                              crossAxisAlignment:
                                                  CrossAxisAlignment.start,
                                              children: [
                                                Text(
                                                  '${inst.tradingSymbol} (${inst.exchangeCode})',
                                                  style: theme
                                                      .textTheme
                                                      .bodyMedium
                                                      ?.copyWith(
                                                        color:
                                                            palette.textPrimary,
                                                        fontWeight:
                                                            FontWeight.w600,
                                                      ),
                                                ),
                                                Text(
                                                  inst.name,
                                                  maxLines: 1,
                                                  overflow:
                                                      TextOverflow.ellipsis,
                                                  style: theme
                                                      .textTheme
                                                      .bodySmall
                                                      ?.copyWith(
                                                        color: palette
                                                            .textSecondary,
                                                      ),
                                                ),
                                              ],
                                            ),
                                          ),
                                          const SizedBox(width: AppSpacing.s12),
                                          AppButton(
                                            text: watched ? 'Added' : 'Add',
                                            variant: watched
                                                ? AppButtonVariant.outlined
                                                : AppButtonVariant.primary,
                                            size: AppButtonSize.small,
                                            onPressed: () {
                                              widget.watchlistRepository
                                                  .toggleInstrument(
                                                    inst.tradingSymbol,
                                                  );
                                            },
                                          ),
                                        ],
                                      ),
                                    );
                                  },
                                );
                        },
                      ),
                    ),
                  ],
                ),
              ),
              actions: [
                AppButton(
                  text: 'Done',
                  variant: AppButtonVariant.text,
                  onPressed: () => Navigator.of(dialogContext).pop(),
                ),
              ],
            );
          },
        );
      },
    );
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    return ListenableBuilder(
      listenable: widget.watchlistRepository,
      builder: (context, _) {
        final entries = widget.watchlistRepository.entries;
        final resolved = <MarketInstrument>[];
        for (final entry in entries) {
          final inst = widget.marketRepository.findBySymbol(
            entry.tradingSymbol,
          );
          if (inst != null) {
            resolved.add(inst);
          }
        }

        final q = _query.trim().toLowerCase();
        var filtered = resolved
            .where((inst) {
              if (q.isEmpty) return true;
              return inst.tradingSymbol.toLowerCase().contains(q) ||
                  inst.name.toLowerCase().contains(q) ||
                  inst.sector.toLowerCase().contains(q);
            })
            .toList(growable: true);

        switch (_sort) {
          case _WatchlistSort.custom:
            break;
          case _WatchlistSort.gainers:
            filtered.sort((a, b) => b.changePercent.compareTo(a.changePercent));
            break;
          case _WatchlistSort.losers:
            filtered.sort((a, b) => a.changePercent.compareTo(b.changePercent));
            break;
          case _WatchlistSort.alphabetical:
            filtered.sort((a, b) => a.tradingSymbol.compareTo(b.tradingSymbol));
            break;
        }

        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            AppCard(
              header: AppSectionHeader(
                title: 'My Watchlist (${entries.length})',
                subtitle: 'Tracked instruments stored locally for this session — independent from portfolio holdings (Demo Quotes)',
                trailing: Wrap(
                  alignment: WrapAlignment.end,
                  spacing: AppSpacing.s8,
                  runSpacing: AppSpacing.s8,
                  children: [
                    const AppStatusBadge(
                      label: 'Demo Quotes',
                      variant: AppStatusVariant.neutral,
                    ),
                    AppButton(
                      text: 'Add Instrument',
                      size: AppButtonSize.small,
                      icon: const Icon(Icons.add_rounded),
                      onPressed: () => _showQuickAddDialog(context),
                    ),
                    AppButton(
                      text: 'Browse Markets',
                      variant: AppButtonVariant.outlined,
                      size: AppButtonSize.small,
                      onPressed: widget.onOpenMarkets,
                    ),
                  ],
                ),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  AppSearchTextField(
                    controller: _searchController,
                    hintText: 'Filter tracked symbols or company names...',
                    semanticsLabel: 'Filter watchlist',
                    onChanged: (value) => setState(() => _query = value),
                    onCleared: () => setState(() => _query = ''),
                  ),
                  const SizedBox(height: AppSpacing.s12),
                  Wrap(
                    spacing: AppSpacing.s8,
                    runSpacing: AppSpacing.s8,
                    children: [
                      for (final sort in _WatchlistSort.values)
                        _SortPill(
                          label: sort.label,
                          selected: _sort == sort,
                          onTap: () => setState(() => _sort = sort),
                        ),
                    ],
                  ),
                  const SizedBox(height: AppSpacing.s16),
                  if (entries.isEmpty)
                    AppEmptyState(
                      icon: const Icon(Icons.bookmark_border_rounded),
                      title: 'Your Watchlist Is Empty',
                      description: 'Track stocks, ETFs, or derivatives from Markets without holding them in your portfolio.',
                      action: AppButton(
                        text: 'Discover in Markets',
                        onPressed: widget.onOpenMarkets,
                      ),
                    )
                  else if (filtered.isEmpty)
                    AppEmptyState(
                      icon: const Icon(Icons.search_off_rounded),
                      title: 'No Matching Watchlist Items',
                      description: 'No tracked instruments match "$_query".',
                      action: AppButton(
                        text: 'Clear search',
                        variant: AppButtonVariant.outlined,
                        size: AppButtonSize.small,
                        onPressed: () {
                          _searchController.clear();
                          setState(() => _query = '');
                        },
                      ),
                    )
                  else
                    ListView.separated(
                      shrinkWrap: true,
                      physics: const NeverScrollableScrollPhysics(),
                      itemCount: filtered.length,
                      separatorBuilder: (_, _) => const AppDivider(),
                      itemBuilder: (context, index) {
                        final inst = filtered[index];
                        return _WatchlistDetailRow(
                          instrument: inst,
                          palette: palette,
                          onOpenDetail: () => widget.onOpenInstrument(inst),
                          onRemove: () => widget.watchlistRepository
                              .removeInstrument(inst.tradingSymbol),
                          onBuy:
                              widget.onStartTrade != null &&
                                  inst.category !=
                                      InstrumentCategory.marketIndex
                              ? () => widget.onStartTrade!(inst, TradeSide.buy)
                              : null,
                          onSell:
                              widget.onStartTrade != null &&
                                  inst.category !=
                                      InstrumentCategory.marketIndex
                              ? () => widget.onStartTrade!(inst, TradeSide.sell)
                              : null,
                        );
                      },
                    ),
                ],
              ),
            ),
          ],
        );
      },
    );
  }
}

class _WatchlistDetailRow extends StatelessWidget {
  const _WatchlistDetailRow({
    required this.instrument,
    required this.palette,
    required this.onOpenDetail,
    required this.onRemove,
    this.onBuy,
    this.onSell,
  });

  final MarketInstrument instrument;
  final AppColorPalette palette;
  final VoidCallback onOpenDetail;
  final VoidCallback onRemove;
  final VoidCallback? onBuy;
  final VoidCallback? onSell;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final movementText =
        '${InrFormatter.format(instrument.changeAmount, signed: true)} (${InrFormatter.formatPercent(instrument.changePercent)})';

    return InkWell(
      onTap: onOpenDetail,
      borderRadius: AppRadius.smallAll,
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: AppSpacing.s12),
        child: LayoutBuilder(
          builder: (context, constraints) {
            final isCompact = constraints.maxWidth < 560;
            final infoBlock = Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Wrap(
                  spacing: AppSpacing.s8,
                  runSpacing: AppSpacing.s4,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Text(
                      instrument.name,
                      style: theme.textTheme.bodyMedium?.copyWith(
                        color: palette.textPrimary,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                    AppStatusBadge(
                      label: instrument.exchangeCode,
                      variant: AppStatusVariant.neutral,
                    ),
                  ],
                ),
                const SizedBox(height: 2),
                Text(
                  '${instrument.tradingSymbol} • ${instrument.sector} • Day Range: ${InrFormatter.format(instrument.lowPrice)} - ${InrFormatter.format(instrument.highPrice)}',
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: palette.textSecondary,
                  ),
                ),
              ],
            );

            final quoteBlock = Column(
              crossAxisAlignment: isCompact
                  ? CrossAxisAlignment.start
                  : CrossAxisAlignment.end,
              children: [
                Text(
                  InrFormatter.format(instrument.lastPrice),
                  style: AppTypography.financialNumber(
                    fontSize: 15,
                    fontWeight: FontWeight.w600,
                    color: palette.textPrimary,
                  ),
                ),
                const SizedBox(height: 2),
                AppGainLossIndicator(
                  text: movementText,
                  direction: instrument.isPositive
                      ? AppGainLossDirection.positive
                      : AppGainLossDirection.negative,
                  fontSize: 12,
                ),
              ],
            );

            final actions = Wrap(
              spacing: AppSpacing.s8,
              runSpacing: AppSpacing.s4,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                if (onBuy != null)
                  AppButton(
                    text: 'Buy',
                    size: AppButtonSize.small,
                    onPressed: onBuy,
                  ),
                if (onSell != null)
                  AppButton(
                    text: 'Sell',
                    variant: AppButtonVariant.outlined,
                    size: AppButtonSize.small,
                    onPressed: onSell,
                  ),
                IconButton(
                  icon: Icon(
                    Icons.delete_outline_rounded,
                    color: palette.textSecondary,
                  ),
                  tooltip: 'Remove ${instrument.tradingSymbol} from watchlist',
                  onPressed: onRemove,
                ),
              ],
            );

            if (isCompact) {
              return Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  infoBlock,
                  const SizedBox(height: AppSpacing.s8),
                  SizedBox(
                    width: double.infinity,
                    child: Wrap(
                      alignment: WrapAlignment.spaceBetween,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      spacing: AppSpacing.s8,
                      runSpacing: AppSpacing.s8,
                      children: [quoteBlock, actions],
                    ),
                  ),
                ],
              );
            }

            return Row(
              crossAxisAlignment: CrossAxisAlignment.center,
              children: [
                Expanded(child: infoBlock),
                const SizedBox(width: AppSpacing.s16),
                quoteBlock,
                const SizedBox(width: AppSpacing.s16),
                actions,
              ],
            );
          },
        ),
      ),
    );
  }
}

class _SortPill extends StatelessWidget {
  const _SortPill({
    required this.label,
    required this.selected,
    required this.onTap,
  });

  final String label;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    return Semantics(
      button: true,
      selected: selected,
      label: 'Sort watchlist by $label',
      child: Material(
        color: selected ? palette.interactiveContainer : palette.surfaceSubtle,
        shape: RoundedRectangleBorder(
          borderRadius: AppRadius.smallAll,
          side: BorderSide(
            color: selected ? palette.interactivePrimary : palette.border,
          ),
        ),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.symmetric(
              horizontal: AppSpacing.s12,
              vertical: AppSpacing.s4,
            ),
            child: Text(
              label,
              style: theme.textTheme.labelMedium?.copyWith(
                color: selected
                    ? palette.onInteractiveContainer
                    : palette.textSecondary,
                fontWeight: selected ? FontWeight.w700 : FontWeight.w500,
              ),
            ),
          ),
        ),
      ),
    );
  }
}
