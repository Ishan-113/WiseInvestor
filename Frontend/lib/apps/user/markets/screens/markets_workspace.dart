import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../../trading/models/trading_models.dart';
import '../../watchlist/data/watchlist_repository.dart';
import '../data/market_repository.dart';
import '../models/market_models.dart';

enum _MarketDiscoveryTab {
  all('All Instruments'),
  gainers('Top Gainers'),
  losers('Top Losers'),
  active('Most Active');

  const _MarketDiscoveryTab(this.label);

  final String label;
}

enum _CategoryFilter {
  all('All'),
  equities('Equities'),
  indices('Indices'),
  derivatives('Derivatives');

  const _CategoryFilter(this.label);

  final String label;
}

/// Complete Markets workspace: simulated benchmark overview, market status,
/// instrument search, category filtering, movers, and drill-down details.
class MarketsWorkspace extends StatefulWidget {
  const MarketsWorkspace({
    super.key,
    required this.marketRepository,
    required this.watchlistRepository,
    required this.onOpenInstrument,
    this.onStartTrade,
  });

  final MarketRepository marketRepository;
  final WatchlistRepository watchlistRepository;
  final ValueChanged<MarketInstrument> onOpenInstrument;
  final void Function(MarketInstrument instrument, TradeSide side)?
  onStartTrade;

  @override
  State<MarketsWorkspace> createState() => _MarketsWorkspaceState();
}

class _MarketsWorkspaceState extends State<MarketsWorkspace> {
  final TextEditingController _searchController = TextEditingController();
  late MarketOverviewData _overview;
  bool _isRefreshing = false;
  String? _refreshError;
  String _searchQuery = '';
  _CategoryFilter _categoryFilter = _CategoryFilter.all;
  _MarketDiscoveryTab _discoveryTab = _MarketDiscoveryTab.all;

  @override
  void initState() {
    super.initState();
    _overview = widget.marketRepository.getInitialOverview();
  }

  @override
  void didUpdateWidget(covariant MarketsWorkspace oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.marketRepository != oldWidget.marketRepository) {
      _overview = widget.marketRepository.getInitialOverview();
      _refreshError = null;
    }
  }

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  Future<void> _refreshOverview() async {
    if (_isRefreshing) return;
    setState(() {
      _isRefreshing = true;
      _refreshError = null;
    });
    try {
      final next = await widget.marketRepository.fetchOverview();
      if (!mounted) return;
      setState(() {
        _overview = next;
        _isRefreshing = false;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _isRefreshing = false;
        _refreshError = 'Unable to refresh simulated market quotes right now. Showing last loaded snapshot.';
      });
    }
  }

  List<MarketInstrument> _filteredInstruments(MarketOverviewData overview) {
    final baseList = switch (_discoveryTab) {
      _MarketDiscoveryTab.all => overview.instruments,
      _MarketDiscoveryTab.gainers => overview.topGainers,
      _MarketDiscoveryTab.losers => overview.topLosers,
      _MarketDiscoveryTab.active => overview.mostActive,
    };

    final query = _searchQuery.trim().toLowerCase();
    return baseList
        .where((inst) {
          final matchesCategory = switch (_categoryFilter) {
            _CategoryFilter.all => true,
            _CategoryFilter.equities =>
              inst.category == InstrumentCategory.equity,
            _CategoryFilter.indices =>
              inst.category == InstrumentCategory.marketIndex,
            _CategoryFilter.derivatives => inst.isDerivative,
          };
          if (!matchesCategory) return false;
          if (query.isEmpty) return true;
          return inst.tradingSymbol.toLowerCase().contains(query) ||
              inst.name.toLowerCase().contains(query) ||
              inst.underlyingSymbol.toLowerCase().contains(query) ||
              inst.sector.toLowerCase().contains(query);
        })
        .toList(growable: false);
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final overview = _overview;
    final filtered = _filteredInstruments(overview);

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        AppCard(
          header: AppSectionHeader(
            title: 'Market Overview',
            subtitle: overview.statusNote,
            trailing: Wrap(
              spacing: AppSpacing.s8,
              runSpacing: AppSpacing.s4,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                AppStatusBadge(
                  label: overview.status.label,
                  variant: AppStatusVariant.neutral,
                  icon: const Icon(Icons.schedule_outlined),
                ),
                const AppStatusBadge(
                  label: 'Simulated Quotes',
                  variant: AppStatusVariant.info,
                ),
                AppIconButton(
                  icon: _isRefreshing
                      ? const SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.refresh_rounded),
                  variant: AppIconButtonVariant.outlined,
                  size: AppButtonSize.small,
                  tooltip: 'Refresh simulated quotes',
                  semanticsLabel: 'Refresh simulated market overview',
                  enabled: !_isRefreshing,
                  onPressed: _refreshOverview,
                ),
              ],
            ),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (_isRefreshing) ...[
                const LinearProgressIndicator(),
                const SizedBox(height: AppSpacing.s12),
              ],
              if (_refreshError != null) ...[
                AppFeedbackBanner(
                  title: 'Refresh Unavailable',
                  message: _refreshError!,
                  variant: AppFeedbackVariant.warning,
                  action: AppButton(
                    text: 'Retry',
                    variant: AppButtonVariant.outlined,
                    size: AppButtonSize.small,
                    onPressed: _refreshOverview,
                  ),
                ),
                const SizedBox(height: AppSpacing.s12),
              ],
              LayoutBuilder(
                builder: (context, constraints) {
                  final columns = constraints.maxWidth >= 680 ? 3 : 1;
                  const spacing = AppSpacing.s12;
                  final itemWidth =
                      (constraints.maxWidth - spacing * (columns - 1)) /
                      columns;

                  return Wrap(
                    spacing: spacing,
                    runSpacing: spacing,
                    children: [
                      for (final indexQuote in overview.indices)
                        SizedBox(
                          width: itemWidth,
                          child: _IndexCard(
                            quote: indexQuote,
                            onTap: () {
                              final inst = widget.marketRepository.findBySymbol(
                                indexQuote.symbol,
                              );
                              if (inst != null) {
                                widget.onOpenInstrument(inst);
                              }
                            },
                          ),
                        ),
                    ],
                  );
                },
              ),
            ],
          ),
        ),
        const SizedBox(height: AppSpacing.s24),
        AppCard(
          header: const AppSectionHeader(
            title: 'Market Discovery',
            subtitle: 'Search equities, indices, and derivatives (Simulated Quotes — Demo)',
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              AppSearchTextField(
                controller: _searchController,
                hintText: 'Search by symbol, company, or underlying (e.g. RELIANCE, NIFTY)',
                semanticsLabel: 'Search market instruments',
                onChanged: (value) => setState(() => _searchQuery = value),
                onCleared: () => setState(() => _searchQuery = ''),
              ),
              const SizedBox(height: AppSpacing.s12),
              Wrap(
                spacing: AppSpacing.s8,
                runSpacing: AppSpacing.s8,
                children: [
                  for (final cat in _CategoryFilter.values)
                    _FilterPill(
                      label: cat.label,
                      selected: _categoryFilter == cat,
                      semanticsLabel: 'Filter market category ${cat.label}',
                      onTap: () => setState(() => _categoryFilter = cat),
                    ),
                ],
              ),
              const SizedBox(height: AppSpacing.s8),
              Wrap(
                spacing: AppSpacing.s8,
                runSpacing: AppSpacing.s8,
                children: [
                  for (final tab in _MarketDiscoveryTab.values)
                    _FilterPill(
                      label: tab.label,
                      selected: _discoveryTab == tab,
                      semanticsLabel: 'Show ${tab.label}',
                      onTap: () => setState(() => _discoveryTab = tab),
                    ),
                ],
              ),
              const SizedBox(height: AppSpacing.s16),
              if (filtered.isEmpty)
                AppEmptyState(
                  icon: const Icon(Icons.search_off_rounded),
                  title: 'No Instruments Found',
                  description: 'Try clearing your search query or switching category filters.',
                  action: AppButton(
                    text: 'Reset filters',
                    variant: AppButtonVariant.outlined,
                    size: AppButtonSize.small,
                    onPressed: () {
                      _searchController.clear();
                      setState(() {
                        _searchQuery = '';
                        _categoryFilter = _CategoryFilter.all;
                        _discoveryTab = _MarketDiscoveryTab.all;
                      });
                    },
                  ),
                )
              else
                ListenableBuilder(
                  listenable: widget.watchlistRepository,
                  builder: (context, _) {
                    return ListView.separated(
                      shrinkWrap: true,
                      physics: const NeverScrollableScrollPhysics(),
                      itemCount: filtered.length,
                      separatorBuilder: (_, _) => const AppDivider(),
                      itemBuilder: (context, index) {
                        final inst = filtered[index];
                        final isWatched = widget.watchlistRepository.isWatched(
                          inst.tradingSymbol,
                        );
                        return _InstrumentRow(
                          instrument: inst,
                          isWatched: isWatched,
                          palette: palette,
                          onTap: () => widget.onOpenInstrument(inst),
                          onToggleWatchlist: () => widget.watchlistRepository
                              .toggleInstrument(inst.tradingSymbol),
                          onBuy:
                              widget.onStartTrade != null &&
                                  inst.category !=
                                      InstrumentCategory.marketIndex
                              ? () => widget.onStartTrade!(inst, TradeSide.buy)
                              : null,
                        );
                      },
                    );
                  },
                ),
            ],
          ),
        ),
      ],
    );
  }
}

class _IndexCard extends StatelessWidget {
  const _IndexCard({required this.quote, required this.onTap});

  final MarketIndexQuote quote;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final val = InrFormatter.format(quote.lastValue, includeSymbol: false);
    final changeText =
        '${InrFormatter.format(quote.changeAmount, includeSymbol: false, signed: true)} '
        '(${InrFormatter.formatPercent(quote.changePercent)})';

    return Material(
      color: palette.surfaceSubtle,
      shape: RoundedRectangleBorder(
        borderRadius: AppRadius.mediumAll,
        side: BorderSide(color: palette.border),
      ),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.all(AppSpacing.s12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Expanded(
                    child: Text(
                      quote.symbol,
                      style: theme.textTheme.labelLarge?.copyWith(
                        color: palette.textPrimary,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                  Text(
                    quote.exchangeCode,
                    style: theme.textTheme.labelSmall?.copyWith(
                      color: palette.textSecondary,
                    ),
                  ),
                ],
              ),
              const SizedBox(height: AppSpacing.s4),
              Text(
                val,
                style: AppTypography.financialNumber(
                  fontSize: 18,
                  fontWeight: FontWeight.w700,
                  color: palette.textPrimary,
                ),
              ),
              const SizedBox(height: 2),
              AppGainLossIndicator(
                text: changeText,
                direction: quote.isPositive
                    ? AppGainLossDirection.positive
                    : AppGainLossDirection.negative,
                fontSize: 12,
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _InstrumentRow extends StatelessWidget {
  const _InstrumentRow({
    required this.instrument,
    required this.isWatched,
    required this.palette,
    required this.onTap,
    required this.onToggleWatchlist,
    this.onBuy,
  });

  final MarketInstrument instrument;
  final bool isWatched;
  final AppColorPalette palette;
  final VoidCallback onTap;
  final VoidCallback onToggleWatchlist;
  final VoidCallback? onBuy;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final changeText =
        '${InrFormatter.format(instrument.changeAmount, signed: true)} (${InrFormatter.formatPercent(instrument.changePercent)})';

    return InkWell(
      onTap: onTap,
      borderRadius: AppRadius.smallAll,
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: AppSpacing.s12),
        child: LayoutBuilder(
          builder: (context, constraints) {
            final isCompact = constraints.maxWidth < 520;
            final infoBlock = Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Wrap(
                  spacing: AppSpacing.s8,
                  runSpacing: AppSpacing.s4,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Text(
                      instrument.tradingSymbol,
                      style: theme.textTheme.bodyMedium?.copyWith(
                        color: palette.textPrimary,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                    AppStatusBadge(
                      label: instrument.exchangeCode,
                      variant: AppStatusVariant.neutral,
                    ),
                    AppStatusBadge(
                      label: instrument.instrumentType,
                      variant: AppStatusVariant.info,
                    ),
                  ],
                ),
                const SizedBox(height: 2),
                Text(
                  instrument.name,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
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
                    fontSize: 14,
                    fontWeight: FontWeight.w600,
                    color: palette.textPrimary,
                  ),
                ),
                const SizedBox(height: 2),
                AppGainLossIndicator(
                  text: changeText,
                  direction: instrument.isPositive
                      ? AppGainLossDirection.positive
                      : AppGainLossDirection.negative,
                  fontSize: 11.5,
                ),
              ],
            );

            final actionRow = Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                IconButton(
                  icon: Icon(
                    isWatched
                        ? Icons.bookmark_rounded
                        : Icons.bookmark_border_rounded,
                    color: isWatched
                        ? palette.interactivePrimary
                        : palette.textSecondary,
                  ),
                  tooltip: isWatched
                      ? 'Remove from watchlist'
                      : 'Add to watchlist',
                  onPressed: onToggleWatchlist,
                ),
                if (onBuy != null)
                  AppButton(
                    text: 'Trade',
                    variant: AppButtonVariant.outlined,
                    size: AppButtonSize.small,
                    onPressed: onBuy,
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
                      children: [quoteBlock, actionRow],
                    ),
                  ),
                ],
              );
            }

            return Row(
              crossAxisAlignment: CrossAxisAlignment.center,
              children: [
                Expanded(child: infoBlock),
                const SizedBox(width: AppSpacing.s8),
                quoteBlock,
                const SizedBox(width: AppSpacing.s8),
                actionRow,
              ],
            );
          },
        ),
      ),
    );
  }
}

class _FilterPill extends StatelessWidget {
  const _FilterPill({
    required this.label,
    required this.selected,
    required this.semanticsLabel,
    required this.onTap,
  });

  final String label;
  final bool selected;
  final String semanticsLabel;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    return Semantics(
      button: true,
      selected: selected,
      label: semanticsLabel,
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
              vertical: AppSpacing.s8,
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
