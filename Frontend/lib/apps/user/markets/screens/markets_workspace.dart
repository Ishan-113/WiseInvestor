import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../../watchlist/data/watchlist_repository.dart';
import '../data/api_market_repository.dart';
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

/// Read-only Markets & Discovery workspace: Market Indices, Top Gainers &
/// Losers, Stocks & Instruments, Search, and drill-down Market Details & Charts.
///
/// Manual order placement is intentionally excluded because WiseInvestor is a
/// researcher-driven suggestion & execution platform.
class MarketsWorkspace extends StatefulWidget {
  const MarketsWorkspace({
    super.key,
    required this.marketRepository,
    required this.watchlistRepository,
    required this.onOpenInstrument,
  });

  final MarketRepository marketRepository;
  final WatchlistRepository watchlistRepository;
  final ValueChanged<MarketInstrument> onOpenInstrument;

  @override
  State<MarketsWorkspace> createState() => _MarketsWorkspaceState();
}

class _MarketsWorkspaceState extends State<MarketsWorkspace> {
  final TextEditingController _searchController = TextEditingController();
  late MarketOverviewData _overview;
  bool _isRefreshing = false;
  bool _isSearchingRemote = false;
  String? _refreshError;
  String _searchQuery = '';
  _CategoryFilter _categoryFilter = _CategoryFilter.all;
  _MarketDiscoveryTab _discoveryTab = _MarketDiscoveryTab.all;
  Timer? _searchDebounce;
  int _searchGeneration = 0;

  @override
  void initState() {
    super.initState();
    _overview = widget.marketRepository.getInitialOverview();
    _attachMarketListener(widget.marketRepository);
    if (_overview.instruments.isEmpty &&
        _overview.indices.isEmpty &&
        widget.marketRepository is ApiMarketRepository) {
      final apiRepo = widget.marketRepository as ApiMarketRepository;
      if (!apiRepo.hasLoaded && !apiRepo.isLoading) {
        _refreshOverview();
      }
    }
  }

  @override
  void didUpdateWidget(covariant MarketsWorkspace oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.marketRepository != oldWidget.marketRepository) {
      _detachMarketListener(oldWidget.marketRepository);
      _attachMarketListener(widget.marketRepository);
      _overview = widget.marketRepository.getInitialOverview();
      _refreshError = null;
    }
  }

  @override
  void dispose() {
    _searchDebounce?.cancel();
    _detachMarketListener(widget.marketRepository);
    _searchController.dispose();
    super.dispose();
  }

  void _attachMarketListener(MarketRepository repo) {
    if (repo is Listenable) {
      (repo as Listenable).addListener(_onMarketRepositoryChanged);
    }
  }

  void _detachMarketListener(MarketRepository repo) {
    if (repo is Listenable) {
      (repo as Listenable).removeListener(_onMarketRepositoryChanged);
    }
  }

  void _onMarketRepositoryChanged() {
    if (!mounted) return;
    setState(() {
      _overview = widget.marketRepository.getInitialOverview();
      if (widget.marketRepository is ApiMarketRepository) {
        final apiRepo = widget.marketRepository as ApiMarketRepository;
        _isRefreshing = apiRepo.isLoading;
        _refreshError = apiRepo.errorMessage;
      }
    });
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
        _refreshError = next.errorMessage;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _isRefreshing = false;
        _refreshError = _overview.isSimulated
            ? 'Unable to refresh simulated market quotes right now. Showing last loaded snapshot.'
            : 'Unable to refresh market quotes from the backend right now. Showing last loaded snapshot.';
      });
    }
  }

  void _onSearchChanged(String value) {
    setState(() => _searchQuery = value);
    final repo = widget.marketRepository;
    if (repo is! ApiMarketRepository) return;

    _searchDebounce?.cancel();
    final trimmed = value.trim();
    if (trimmed.isEmpty) {
      setState(() => _isSearchingRemote = false);
      return;
    }

    _searchDebounce = Timer(const Duration(milliseconds: 300), () async {
      final gen = ++_searchGeneration;
      if (mounted) setState(() => _isSearchingRemote = true);
      try {
        final cat = switch (_categoryFilter) {
          _CategoryFilter.equities => InstrumentCategory.equity,
          _CategoryFilter.indices => InstrumentCategory.marketIndex,
          _CategoryFilter.derivatives => null,
          _CategoryFilter.all => null,
        };
        await repo.searchRemote(query: trimmed, category: cat);
      } catch (_) {
        // Keep local filtered instruments visible if remote search fails.
      } finally {
        if (mounted && gen == _searchGeneration) {
          setState(() => _isSearchingRemote = false);
        }
      }
    });
  }

  Future<void> _toggleWatchlist(String symbol) async {
    try {
      await widget.watchlistRepository.toggleInstrument(symbol);
    } catch (_) {
      // WatchlistRepository exposes errorMessage via notifyListeners().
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
    final sourceBadgeLabel = overview.isSimulated
        ? 'Simulated Quotes'
        : (overview.providerLabel != null
              ? 'Feed: ${overview.providerLabel}'
              : overview.status.label);

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        AppCard(
          header: AppSectionHeader(
            title: 'Market Indices & Status',
            subtitle: overview.statusNote,
            trailing: Wrap(
              spacing: AppSpacing.s8,
              runSpacing: AppSpacing.s4,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                AppStatusBadge(
                  label: sourceBadgeLabel,
                  variant: overview.isSimulated
                      ? AppStatusVariant.neutral
                      : AppStatusVariant.info,
                  icon: const Icon(Icons.schedule_outlined),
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
                  tooltip: overview.isSimulated
                      ? 'Refresh simulated quotes'
                      : 'Refresh market overview',
                  semanticsLabel: overview.isSimulated
                      ? 'Refresh simulated quotes'
                      : 'Refresh market overview',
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
              if (overview.indices.isEmpty && !_isRefreshing)
                const AppEmptyState(
                  icon: Icon(Icons.show_chart_rounded),
                  title: 'No Market Indices Available',
                  description: 'Benchmark index quotes are not yet available from the backend.',
                  padding: EdgeInsets.symmetric(vertical: AppSpacing.s16),
                )
              else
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
                                final inst = widget.marketRepository
                                    .findBySymbol(indexQuote.symbol);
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
            title: 'Stocks, Instruments & Top Movers',
            subtitle: 'Search instruments and open Market Details & Charts (read-only market discovery)',
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              AppSearchTextField(
                controller: _searchController,
                hintText: 'Search by symbol, company, or underlying (e.g. RELIANCE, NIFTY)',
                semanticsLabel: 'Search market instruments',
                onChanged: _onSearchChanged,
                onCleared: () {
                  _searchDebounce?.cancel();
                  setState(() {
                    _searchQuery = '';
                    _isSearchingRemote = false;
                  });
                },
              ),
              if (_isSearchingRemote) ...[
                const SizedBox(height: AppSpacing.s8),
                const LinearProgressIndicator(),
              ],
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
              ListenableBuilder(
                listenable: widget.watchlistRepository,
                builder: (context, _) {
                  final watchlistError =
                      widget.watchlistRepository.errorMessage;
                  return Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      if (watchlistError != null) ...[
                        AppFeedbackBanner(
                          title: 'Watchlist Notice',
                          message: watchlistError,
                          variant: AppFeedbackVariant.warning,
                          onDismiss: widget.watchlistRepository.clearError,
                        ),
                        const SizedBox(height: AppSpacing.s12),
                      ],
                      if (filtered.isEmpty)
                        AppEmptyState(
                          icon: const Icon(Icons.search_off_rounded),
                          title: 'No Instruments Found',
                          description: overview.instruments.isEmpty
                              ? 'No instruments have been loaded from the backend yet.'
                              : (_discoveryTab == _MarketDiscoveryTab.gainers ||
                                        _discoveryTab ==
                                            _MarketDiscoveryTab.losers
                                    ? 'No instruments show positive/negative movement in the current backend snapshot.'
                                    : 'Try clearing your search query or switching category filters.'),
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
                        ListView.separated(
                          shrinkWrap: true,
                          physics: const NeverScrollableScrollPhysics(),
                          itemCount: filtered.length,
                          separatorBuilder: (_, _) => const AppDivider(),
                          itemBuilder: (context, index) {
                            final inst = filtered[index];
                            final isWatched = widget.watchlistRepository
                                .isWatched(inst.tradingSymbol);
                            return _InstrumentRow(
                              instrument: inst,
                              isWatched: isWatched,
                              palette: palette,
                              onTap: () => widget.onOpenInstrument(inst),
                              onToggleWatchlist: () =>
                                  _toggleWatchlist(inst.tradingSymbol),
                            );
                          },
                        ),
                    ],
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
  });

  final MarketInstrument instrument;
  final bool isWatched;
  final AppColorPalette palette;
  final VoidCallback onTap;
  final VoidCallback onToggleWatchlist;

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
                  instrument.hasQuote
                      ? InrFormatter.format(instrument.lastPrice)
                      : InrFormatter.formatOrUnavailable(null),
                  style: AppTypography.financialNumber(
                    fontSize: 14,
                    fontWeight: FontWeight.w600,
                    color: palette.textPrimary,
                  ),
                ),
                const SizedBox(height: 2),
                if (instrument.hasQuote)
                  AppGainLossIndicator(
                    text: changeText,
                    direction: instrument.isPositive
                        ? AppGainLossDirection.positive
                        : AppGainLossDirection.negative,
                    fontSize: 11.5,
                  )
                else
                  Text(
                    'Quote unavailable',
                    style: theme.textTheme.labelSmall?.copyWith(
                      color: palette.textSecondary,
                    ),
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
                AppButton(
                  text: 'Details',
                  variant: AppButtonVariant.outlined,
                  size: AppButtonSize.small,
                  onPressed: onTap,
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
