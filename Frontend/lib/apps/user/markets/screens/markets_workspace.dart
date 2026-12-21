import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../watchlist/data/watchlist_repository.dart';
import '../data/api_market_repository.dart';
import '../data/market_repository.dart';
import '../models/market_models.dart';

enum _CategoryFilter {
  all('All'),
  equities('Equities'),
  indices('Indices'),
  derivatives('Derivatives');

  const _CategoryFilter(this.label);

  final String label;
}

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
  Timer? _searchDebounce;
  int _searchGeneration = 0;

  @override
  void initState() {
    super.initState();
    _overview = widget.marketRepository.getInitialOverview();
    _refreshError = _overview.errorMessage;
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
        _refreshError = 'Unable to refresh the instrument catalog.';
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
    final baseList = overview.instruments;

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
    final viewportHeight = MediaQuery.sizeOf(context).height;
    final tableMaxBodyHeight = (viewportHeight - 310).clamp(280.0, 580.0);

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        AppCard(
          padding: const EdgeInsets.symmetric(
            horizontal: AppSpacing.s12,
            vertical: AppSpacing.s8,
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                children: [
                  Expanded(
                    child: Text(
                      'Market catalog',
                      style: theme.textTheme.titleMedium,
                    ),
                  ),
                  IconButton(
                    tooltip: 'Refresh catalog',
                    onPressed: _isRefreshing ? null : _refreshOverview,
                    icon: const Icon(Icons.refresh),
                  ),
                ],
              ),
              Wrap(
                spacing: 12,
                runSpacing: 8,
                children: [
                  for (final benchmark in const [
                    ('NIFTY 50', 'NSE'),
                    ('NIFTY BANK', 'NSE'),
                    ('SENSEX', 'BSE'),
                  ])
                    Chip(
                      label: Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Text(benchmark.$1),
                          const SizedBox(width: 8),
                          Text(benchmark.$2, style: theme.textTheme.labelSmall),
                        ],
                      ),
                    ),
                ],
              ),
              if (_refreshError != null) ...[
                const SizedBox(height: AppSpacing.s8),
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
              ],
            ],
          ),
        ),
        const SizedBox(height: AppSpacing.s8),
        // 2. Compact Toolbar + Sticky-Header Instrument Table
        AppCard(
          padding: const EdgeInsets.all(AppSpacing.s12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              LayoutBuilder(
                builder: (context, constraints) {
                  final searchField = AppSearchTextField(
                    controller: _searchController,
                    hintText: 'Search symbol, company, or underlying...',
                    semanticsLabel: 'Search market instruments',
                    onChanged: _onSearchChanged,
                    onCleared: () {
                      _searchDebounce?.cancel();
                      setState(() {
                        _searchQuery = '';
                        _isSearchingRemote = false;
                      });
                    },
                  );
                  final categoryPills = Wrap(
                    spacing: AppSpacing.s8,
                    runSpacing: AppSpacing.s4,
                    children: [
                      for (final cat in _CategoryFilter.values)
                        _FilterPill(
                          label: cat.label,
                          selected: _categoryFilter == cat,
                          semanticsLabel: 'Filter market category ${cat.label}',
                          onTap: () => setState(() => _categoryFilter = cat),
                        ),
                    ],
                  );

                  if (constraints.maxWidth >= 860) {
                    return Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Row(
                          crossAxisAlignment: CrossAxisAlignment.center,
                          children: [
                            Expanded(child: searchField),
                            const SizedBox(width: AppSpacing.s12),
                            categoryPills,
                          ],
                        ),
                        const SizedBox(height: AppSpacing.s8),
                        Row(
                          children: [
                            const Spacer(),
                            Text(
                              '${filtered.length} instruments',
                              style: theme.textTheme.labelSmall?.copyWith(
                                color: palette.textSecondary,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                          ],
                        ),
                      ],
                    );
                  }

                  return Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      searchField,
                      const SizedBox(height: AppSpacing.s8),
                      categoryPills,
                    ],
                  );
                },
              ),
              if (_isSearchingRemote) ...[
                const SizedBox(height: AppSpacing.s8),
                const LinearProgressIndicator(minHeight: 2),
              ],
              const SizedBox(height: AppSpacing.s12),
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
                        const SizedBox(height: AppSpacing.s8),
                      ],
                      if (filtered.isEmpty && _isRefreshing)
                        const AppTableSkeleton(
                          rows: 6,
                          message: 'Loading market instruments...',
                        )
                      else if (filtered.isEmpty)
                        AppEmptyState(
                          icon: const Icon(Icons.search_off_rounded),
                          title: 'No Instruments Found',
                          description: overview.instruments.isEmpty
                              ? 'No instruments have been loaded from the backend yet.'
                              : 'Try another symbol or category.',
                          action: AppButton(
                            text: 'Reset filters',
                            variant: AppButtonVariant.outlined,
                            size: AppButtonSize.small,
                            onPressed: () {
                              _searchController.clear();
                              setState(() {
                                _searchQuery = '';
                                _categoryFilter = _CategoryFilter.all;
                              });
                            },
                          ),
                        )
                      else
                        LayoutBuilder(
                          builder: (context, constraints) {
                            final showTableHeader = constraints.maxWidth >= 680;
                            return Material(
                              color: palette.surface,
                              shape: RoundedRectangleBorder(
                                borderRadius: AppRadius.mediumAll,
                                side: BorderSide(color: palette.border),
                              ),
                              clipBehavior: Clip.antiAlias,
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.stretch,
                                children: [
                                  if (showTableHeader)
                                    const AppTableHeaderBar(
                                      columns: <AppDataColumn>[
                                        AppDataColumn(
                                          label: 'Instrument',
                                          flex: 4,
                                        ),
                                        AppDataColumn(
                                          label: 'Type',
                                          width: 100,
                                        ),
                                        AppDataColumn(
                                          label: 'Actions',
                                          numeric: true,
                                          width: 160,
                                        ),
                                      ],
                                    ),
                                  ConstrainedBox(
                                    constraints: BoxConstraints(
                                      maxHeight: tableMaxBodyHeight,
                                    ),
                                    child: ListView.separated(
                                      shrinkWrap: true,
                                      itemCount: filtered.length,
                                      separatorBuilder: (_, _) =>
                                          const AppDivider(),
                                      itemBuilder: (context, index) {
                                        final inst = filtered[index];
                                        final isWatched = widget
                                            .watchlistRepository
                                            .isWatched(inst.tradingSymbol);
                                        return _InstrumentRow(
                                          instrument: inst,
                                          isWatched: isWatched,
                                          showTableColumns: showTableHeader,
                                          palette: palette,
                                          onTap: () =>
                                              widget.onOpenInstrument(inst),
                                          onToggleWatchlist: () =>
                                              _toggleWatchlist(
                                                inst.tradingSymbol,
                                              ),
                                        );
                                      },
                                    ),
                                  ),
                                ],
                              ),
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

class _InstrumentRow extends StatelessWidget {
  const _InstrumentRow({
    required this.instrument,
    required this.isWatched,
    required this.showTableColumns,
    required this.palette,
    required this.onTap,
    required this.onToggleWatchlist,
  });

  final MarketInstrument instrument;
  final bool isWatched;
  final bool showTableColumns;
  final AppColorPalette palette;
  final VoidCallback onTap;
  final VoidCallback onToggleWatchlist;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);

    final actionRow = Row(
      mainAxisSize: MainAxisSize.min,
      mainAxisAlignment: MainAxisAlignment.end,
      children: [
        IconButton(
          visualDensity: VisualDensity.compact,
          constraints: const BoxConstraints.tightFor(width: 32, height: 32),
          padding: EdgeInsets.zero,
          icon: Icon(
            isWatched ? Icons.bookmark_rounded : Icons.bookmark_border_rounded,
            size: 18,
            color: isWatched
                ? palette.interactivePrimary
                : palette.textSecondary,
          ),
          tooltip: isWatched ? 'Remove from watchlist' : 'Add to watchlist',
          onPressed: onToggleWatchlist,
        ),
        const SizedBox(width: AppSpacing.s4),
        AppButton(
          text: 'Details',
          variant: AppButtonVariant.outlined,
          size: AppButtonSize.small,
          onPressed: onTap,
        ),
      ],
    );

    if (!showTableColumns) {
      return InkWell(
        onTap: onTap,
        child: Container(
          constraints: const BoxConstraints(
            minHeight: AppTableDensity.rowMinHeight,
          ),
          padding: AppTableDensity.cellPadding,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Wrap(
                          spacing: AppSpacing.s4,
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
                    ),
                  ),
                ],
              ),
              const SizedBox(height: AppSpacing.s8),
              SizedBox(
                width: double.infinity,
                child: Wrap(
                  alignment: WrapAlignment.spaceBetween,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  spacing: AppSpacing.s8,
                  runSpacing: AppSpacing.s8,
                  children: [actionRow],
                ),
              ),
            ],
          ),
        ),
      );
    }

    return InkWell(
      onTap: onTap,
      child: Container(
        constraints: const BoxConstraints(
          minHeight: AppTableDensity.rowMinHeight,
        ),
        padding: AppTableDensity.cellPadding,
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.center,
          children: [
            Expanded(
              flex: 4,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    instrument.tradingSymbol,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: theme.textTheme.bodyMedium?.copyWith(
                      color: palette.textPrimary,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  const SizedBox(height: 1),
                  Text(
                    instrument.name,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: theme.textTheme.labelSmall?.copyWith(
                      color: palette.textSecondary,
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(width: AppTableDensity.columnGap),
            SizedBox(
              width: 100,
              child: Wrap(
                spacing: AppSpacing.s4,
                runSpacing: AppSpacing.s4,
                children: [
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
            ),
            const SizedBox(width: AppTableDensity.columnGap),
            SizedBox(width: 160, child: actionRow),
          ],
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
              horizontal: AppSpacing.s8,
              vertical: AppSpacing.s4,
            ),
            child: Text(
              label,
              style: theme.textTheme.labelSmall?.copyWith(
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
