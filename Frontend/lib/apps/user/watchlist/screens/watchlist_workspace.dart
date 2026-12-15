import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_semantic_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../../markets/data/api_market_repository.dart';
import '../../markets/data/market_repository.dart';
import '../../markets/models/market_models.dart';
import '../../recommendations/data/recommendation_repository.dart';
import '../../recommendations/data/suggestion_decision_repository.dart';
import '../../recommendations/models/recommendation_models.dart';
import '../data/watchlist_repository.dart';

enum _WatchlistSort {
  custom('Added Order'),
  gainers('Top Gainers'),
  losers('Top Losers'),
  alphabetical('Symbol A-Z');

  const _WatchlistSort(this.label);

  final String label;
}

/// Personal Watchlist workspace displaying tracked symbols, genuine market
/// quotes when available, and related researcher suggestions + statuses.
///
/// Manual Buy/Sell actions are excluded because WiseInvestor only executes
/// researcher-published suggestions after detail review and confirmation.
class WatchlistWorkspace extends StatefulWidget {
  const WatchlistWorkspace({
    super.key,
    required this.watchlistRepository,
    required this.marketRepository,
    required this.onOpenInstrument,
    required this.onOpenMarkets,
    this.recommendationRepository,
    this.decisionRepository,
    this.onSelectRecommendation,
    this.clock,
  });

  final WatchlistRepository watchlistRepository;
  final MarketRepository marketRepository;
  final ValueChanged<MarketInstrument> onOpenInstrument;
  final VoidCallback onOpenMarkets;
  final RecommendationRepository? recommendationRepository;
  final SuggestionDecisionRepository? decisionRepository;
  final ValueChanged<WiseRecommendation>? onSelectRecommendation;
  final DateTime Function()? clock;

  @override
  State<WatchlistWorkspace> createState() => _WatchlistWorkspaceState();
}

class _WatchlistWorkspaceState extends State<WatchlistWorkspace> {
  final TextEditingController _searchController = TextEditingController();
  String _query = '';
  _WatchlistSort _sort = _WatchlistSort.custom;
  final Set<String> _removingSymbols = <String>{};

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  Future<void> _toggleWatchlistSafe(String symbol) async {
    try {
      await widget.watchlistRepository.toggleInstrument(symbol);
    } catch (_) {
      // Errors are surfaced via watchlistRepository.errorMessage.
    }
  }

  Future<void> _removeWatchlistSafe(String symbol) async {
    final normalized = symbol.trim().toUpperCase();
    if (_removingSymbols.contains(normalized)) return;

    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Remove from Watchlist?'),
        content: Text('Remove $normalized from your watchlist?'),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: const Text('Cancel'),
          ),
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: const Text('Remove'),
          ),
        ],
      ),
    );
    if (confirmed != true ||
        !mounted ||
        _removingSymbols.contains(normalized)) {
      return;
    }

    setState(() => _removingSymbols.add(normalized));
    try {
      await widget.watchlistRepository.removeInstrument(normalized);
    } catch (_) {
      // The repository exposes an actionable error in errorMessage.
    } finally {
      if (mounted) {
        setState(() => _removingSymbols.remove(normalized));
      }
    }
  }

  Future<void> _showQuickAddDialog(BuildContext context) async {
    var dialogQuery = '';

    await showDialog<void>(
      context: context,
      builder: (dialogContext) {
        return StatefulBuilder(
          builder: (context, setDialogState) {
            final allInstruments = widget.marketRepository.getAllInstruments();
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
                      onChanged: (v) async {
                        setDialogState(() => dialogQuery = v);
                        final repo = widget.marketRepository;
                        if (repo is ApiMarketRepository &&
                            v.trim().length >= 2) {
                          try {
                            await repo.searchRemote(query: v.trim());
                            if (dialogContext.mounted) {
                              setDialogState(() {});
                            }
                          } catch (_) {}
                        }
                      },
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
                                            enabled:
                                                !watched ||
                                                widget
                                                    .watchlistRepository
                                                    .supportsRemove,
                                            onPressed: () =>
                                                _toggleWatchlistSafe(
                                                  inst.tradingSymbol,
                                                ),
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
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;
    final now = (widget.clock ?? DateTime.now)();

    final listenables = <Listenable>[
      widget.watchlistRepository,
      if (widget.marketRepository is Listenable)
        widget.marketRepository as Listenable,
      if (widget.recommendationRepository is Listenable)
        widget.recommendationRepository as Listenable,
      if (widget.decisionRepository != null) widget.decisionRepository!,
    ];

    return ListenableBuilder(
      listenable: Listenable.merge(listenables),
      builder: (context, _) {
        final entries = widget.watchlistRepository.entries;
        final resolved = <MarketInstrument>[];
        for (final entry in entries) {
          final inst =
              widget.marketRepository.findBySymbol(entry.tradingSymbol) ??
              MarketInstrument(
                id: 0,
                tradingSymbol: entry.tradingSymbol,
                underlyingSymbol: entry.tradingSymbol,
                name: entry.tradingSymbol,
                exchangeCode: 'NSE',
                supportedExchanges: const <String>['NSE'],
                category: InstrumentCategory.equity,
                instrumentType: 'EQ',
                segment: 'EQUITY',
                sector: 'Watchlist',
                lastPrice: 0,
                openPrice: 0,
                highPrice: 0,
                lowPrice: 0,
                previousClose: 0,
                volume: 0,
                hasQuote: false,
                isSimulated: widget.watchlistRepository.isSimulatedMode,
              );
          resolved.add(inst);
        }

        final isSimulated =
            widget.watchlistRepository.isSimulatedMode ||
            resolved.any((i) => i.isSimulated);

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

        final errorMsg = widget.watchlistRepository.errorMessage;

        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            AppCard(
              header: AppSectionHeader(
                title: 'My Watchlist (${entries.length})',
                trailing: Wrap(
                  alignment: WrapAlignment.end,
                  spacing: AppSpacing.s8,
                  runSpacing: AppSpacing.s8,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    AppStatusBadge(
                      label: isSimulated
                          ? 'Simulated quotes'
                          : (widget.watchlistRepository.isLoading
                                ? 'Syncing...'
                                : 'Backend Synced'),
                      variant: isSimulated
                          ? AppStatusVariant.neutral
                          : AppStatusVariant.info,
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
                  if (widget.watchlistRepository.isLoading) ...[
                    const LinearProgressIndicator(),
                    const SizedBox(height: AppSpacing.s12),
                  ],
                  if (errorMsg != null) ...[
                    AppFeedbackBanner(
                      title: 'Watchlist Error',
                      message: errorMsg,
                      variant: AppFeedbackVariant.error,
                      onDismiss: widget.watchlistRepository.clearError,
                    ),
                    const SizedBox(height: AppSpacing.s12),
                  ],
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
                  if (entries.isEmpty && widget.watchlistRepository.isLoading)
                    const Padding(
                      padding: EdgeInsets.symmetric(vertical: AppSpacing.s8),
                      child: AppTableSkeleton(
                        rows: 5,
                        message: 'Loading watchlist...',
                      ),
                    )
                  else if (entries.isEmpty && errorMsg != null)
                    AppErrorState(
                      title: 'Unable to Load Watchlist',
                      description: errorMsg,
                      onRetry: widget.watchlistRepository.load,
                    )
                  else if (entries.isEmpty)
                    AppEmptyState(
                      icon: const Icon(Icons.bookmark_border_rounded),
                      title: 'Your Watchlist Is Empty',
                      description: 'Track stocks, ETFs, or derivatives from Market to monitor quotes and linked researcher recommendations.',
                      action: AppButton(
                        text: 'Discover in Market',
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
                    LayoutBuilder(
                      builder: (context, constraints) {
                        final isCompact = constraints.maxWidth < 640;
                        final listView = ListView.separated(
                          shrinkWrap: true,
                          physics: const NeverScrollableScrollPhysics(),
                          itemCount: filtered.length,
                          separatorBuilder: (_, _) => const AppDivider(),
                          itemBuilder: (context, index) {
                            final inst = filtered[index];
                            final related =
                                widget.recommendationRepository?.forInstrument(
                                  inst.tradingSymbol,
                                ) ??
                                const <WiseRecommendation>[];

                            return _WatchlistDetailRow(
                              instrument: inst,
                              relatedSuggestions: related,
                              decisionRepository: widget.decisionRepository,
                              now: now,
                              palette: palette,
                              isCompact: isCompact,
                              supportsRemove:
                                  widget.watchlistRepository.supportsRemove,
                              isRemoving: _removingSymbols.contains(
                                inst.tradingSymbol,
                              ),
                              onOpenDetail: () => widget.onOpenInstrument(inst),
                              onRemove: () =>
                                  _removeWatchlistSafe(inst.tradingSymbol),
                              onSelectSuggestion: widget.onSelectRecommendation,
                            );
                          },
                        );

                        if (isCompact) {
                          return listView;
                        }

                        return Container(
                          decoration: BoxDecoration(
                            color: palette.surface,
                            borderRadius: AppRadius.mediumAll,
                            border: Border.all(color: palette.border),
                          ),
                          clipBehavior: Clip.antiAlias,
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              const AppTableHeaderBar(
                                columns: <AppDataColumn>[
                                  AppDataColumn(
                                    label: 'Instrument & Ideas',
                                    flex: 5,
                                  ),
                                  AppDataColumn(
                                    label: 'LTP / 1D',
                                    numeric: true,
                                    width: 172,
                                  ),
                                  AppDataColumn(
                                    label: 'Actions',
                                    numeric: true,
                                    width: 152,
                                  ),
                                ],
                              ),
                              listView,
                            ],
                          ),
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
    required this.relatedSuggestions,
    required this.decisionRepository,
    required this.now,
    required this.palette,
    required this.isCompact,
    required this.supportsRemove,
    required this.isRemoving,
    required this.onOpenDetail,
    required this.onRemove,
    this.onSelectSuggestion,
  });

  final MarketInstrument instrument;
  final List<WiseRecommendation> relatedSuggestions;
  final SuggestionDecisionRepository? decisionRepository;
  final DateTime now;
  final AppColorPalette palette;
  final bool isCompact;
  final bool supportsRemove;
  final bool isRemoving;
  final VoidCallback onOpenDetail;
  final VoidCallback onRemove;
  final ValueChanged<WiseRecommendation>? onSelectSuggestion;

  AppStatusVariant _suggestionBadgeVariant(
    WiseRecommendation rec,
    SuggestionEffectiveState? state,
  ) {
    if (state != null) {
      return switch (state) {
        SuggestionEffectiveState.newSuggestion => AppStatusVariant.info,
        SuggestionEffectiveState.accepted => AppStatusVariant.success,
        SuggestionEffectiveState.updated => AppStatusVariant.warning,
        SuggestionEffectiveState.declined => AppStatusVariant.neutral,
        SuggestionEffectiveState.expired => AppStatusVariant.neutral,
        SuggestionEffectiveState.cancelled => AppStatusVariant.danger,
        SuggestionEffectiveState.paused => AppStatusVariant.warning,
        SuggestionEffectiveState.closed => AppStatusVariant.info,
      };
    }
    return rec.status.isActionable
        ? AppStatusVariant.info
        : AppStatusVariant.neutral;
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final movementText =
        '${InrFormatter.format(instrument.changeAmount, signed: true)} (${InrFormatter.formatPercent(instrument.changePercent)})';
    final dayRangeText = instrument.hasQuote
        ? '${InrFormatter.format(instrument.lowPrice)} - ${InrFormatter.format(instrument.highPrice)}'
        : '—';

    return InkWell(
      onTap: onOpenDetail,
      borderRadius: isCompact ? AppRadius.smallAll : BorderRadius.zero,
      child: Container(
        constraints: const BoxConstraints(
          minHeight: AppTableDensity.rowMinHeight,
        ),
        padding: isCompact
            ? const EdgeInsets.symmetric(vertical: AppSpacing.s12)
            : AppTableDensity.cellPadding,
        child: Builder(
          builder: (context) {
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
                  '${instrument.tradingSymbol} • ${instrument.sector} • Day Range: $dayRangeText',
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: palette.textSecondary,
                  ),
                ),
                if (relatedSuggestions.isNotEmpty) ...[
                  const SizedBox(height: AppSpacing.s8),
                  Wrap(
                    spacing: AppSpacing.s8,
                    runSpacing: AppSpacing.s4,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: relatedSuggestions
                        .map((rec) {
                          final state = decisionRepository?.resolveState(
                            rec,
                            now,
                          );
                          final statusLabel = state?.label ?? rec.status.label;
                          final variant = _suggestionBadgeVariant(rec, state);
                          final semantic = theme.extension<AppSemanticColors>();
                          final tint = switch (variant) {
                            AppStatusVariant.neutral =>
                              semantic?.neutral ?? const Color(0xFF64748B),
                            AppStatusVariant.success =>
                              semantic?.positive ?? const Color(0xFF16A34A),
                            AppStatusVariant.warning =>
                              semantic?.warning ?? const Color(0xFFD97706),
                            AppStatusVariant.danger =>
                              semantic?.negative ?? const Color(0xFFDC2626),
                            AppStatusVariant.info =>
                              semantic?.info ?? const Color(0xFF0284C7),
                          };
                          final tintBackground = switch (variant) {
                            AppStatusVariant.neutral =>
                              semantic?.neutralSubtle ??
                                  const Color(0xFFF1F5F9),
                            AppStatusVariant.success =>
                              semantic?.positiveSubtle ??
                                  const Color(0xFFDCFCE7),
                            AppStatusVariant.warning =>
                              semantic?.warningSubtle ??
                                  const Color(0xFFFEF3C7),
                            AppStatusVariant.danger =>
                              semantic?.negativeSubtle ??
                                  const Color(0xFFFEE2E2),
                            AppStatusVariant.info =>
                              semantic?.infoSubtle ?? const Color(0xFFE0F2FE),
                          };
                          return ActionChip(
                            avatar: Icon(
                              Icons.lightbulb_outline_rounded,
                              size: 16,
                              color: tint,
                            ),
                            label: Text(
                              '${rec.recommendationCode} • ${rec.directionSummary} • $statusLabel',
                            ),
                            labelStyle: theme.textTheme.labelSmall?.copyWith(
                              color: tint,
                              fontWeight: FontWeight.w600,
                            ),
                            backgroundColor: tintBackground,
                            side: BorderSide(
                              color: tint.withValues(alpha: 0.25),
                            ),
                            materialTapTargetSize:
                                MaterialTapTargetSize.shrinkWrap,
                            onPressed: onSelectSuggestion != null
                                ? () => onSelectSuggestion!(rec)
                                : onOpenDetail,
                          );
                        })
                        .toList(growable: false),
                  ),
                ] else ...[
                  const SizedBox(height: 4),
                  Wrap(
                    spacing: AppSpacing.s8,
                    children: const [
                      AppStatusBadge(
                        label: 'No active recommendation',
                        variant: AppStatusVariant.neutral,
                      ),
                    ],
                  ),
                ],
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
                    fontSize: 15,
                    fontWeight: FontWeight.w600,
                    color: palette.textPrimary,
                  ),
                ),
                const SizedBox(height: 2),
                if (instrument.hasQuote)
                  FittedBox(
                    fit: BoxFit.scaleDown,
                    alignment: isCompact
                        ? Alignment.centerLeft
                        : Alignment.centerRight,
                    child: AppGainLossIndicator(
                      text: movementText,
                      direction: instrument.isPositive
                          ? AppGainLossDirection.positive
                          : AppGainLossDirection.negative,
                      fontSize: 12,
                    ),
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

            final actions = Wrap(
              spacing: AppSpacing.s8,
              runSpacing: AppSpacing.s4,
              alignment: WrapAlignment.end,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                AppButton(
                  text: 'Details',
                  variant: AppButtonVariant.outlined,
                  size: AppButtonSize.small,
                  onPressed: onOpenDetail,
                ),
                IconButton(
                  icon: isRemoving
                      ? const SizedBox(
                          width: 20,
                          height: 20,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : Icon(
                          Icons.delete_outline_rounded,
                          color: supportsRemove
                              ? palette.textSecondary
                              : palette.textMuted,
                        ),
                  tooltip: 'Remove ${instrument.tradingSymbol} from watchlist',
                  onPressed: supportsRemove && !isRemoving ? onRemove : null,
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
                Expanded(flex: 5, child: infoBlock),
                const SizedBox(width: AppTableDensity.columnGap),
                SizedBox(
                  width: 172,
                  child: Align(
                    alignment: Alignment.centerRight,
                    child: quoteBlock,
                  ),
                ),
                const SizedBox(width: AppTableDensity.columnGap),
                SizedBox(
                  width: 152,
                  child: Align(
                    alignment: Alignment.centerRight,
                    child: actions,
                  ),
                ),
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
