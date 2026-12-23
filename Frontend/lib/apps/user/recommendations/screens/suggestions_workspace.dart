import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_semantic_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../shared/broker_boundary.dart';
import '../../trading/data/order_repository.dart';
import '../data/api_recommendation_repository.dart';
import '../data/recommendation_repository.dart';
import '../data/suggestion_decision_repository.dart';
import '../models/recommendation_models.dart';
import 'recommendation_detail_screen.dart';

/// Embeddable Suggestions directory body used by both the `Recommendations`
/// main navigation tab and the push-routed [RecommendationsScreen].
///
/// Listing cards display a concise strategy summary with fixed grid heights
/// and a single meta line (direction · legs · risk), plus a `View Details` action.
class SuggestionsWorkspace extends StatefulWidget {
  const SuggestionsWorkspace({
    super.key,
    required this.recommendationRepository,
    required this.decisionRepository,
    this.brokerRepository,
    this.orderRepository,
    this.onOpenAccount,
    this.onOpenTrades,
    this.clock,
  });

  final RecommendationRepository recommendationRepository;
  final SuggestionDecisionRepository decisionRepository;
  final BrokerConnectionRepository? brokerRepository;
  final OrderRepository? orderRepository;
  final VoidCallback? onOpenAccount;
  final VoidCallback? onOpenTrades;
  final DateTime Function()? clock;

  @override
  State<SuggestionsWorkspace> createState() => _SuggestionsWorkspaceState();
}

class _SuggestionsWorkspaceState extends State<SuggestionsWorkspace> {
  final TextEditingController _searchController = TextEditingController();

  late List<WiseRecommendation> _suggestions;
  String _query = '';
  SuggestionFilter _statusFilter = SuggestionFilter.all;
  RecommendationCategory? _categoryFilter;
  bool _isRefreshing = false;
  String? _loadError;

  @override
  void initState() {
    super.initState();
    _suggestions = widget.recommendationRepository.getInitialRecommendations();
    _attachRepoListener(widget.recommendationRepository);
    if (_suggestions.isEmpty &&
        widget.recommendationRepository is ApiRecommendationRepository) {
      final apiRepo =
          widget.recommendationRepository as ApiRecommendationRepository;
      if (!apiRepo.hasLoaded && !apiRepo.isLoading) {
        _refresh();
      }
    }
  }

  @override
  void didUpdateWidget(covariant SuggestionsWorkspace oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.recommendationRepository != oldWidget.recommendationRepository) {
      _detachRepoListener(oldWidget.recommendationRepository);
      _attachRepoListener(widget.recommendationRepository);
      _suggestions = widget.recommendationRepository
          .getInitialRecommendations();
    }
  }

  @override
  void dispose() {
    _detachRepoListener(widget.recommendationRepository);
    _searchController.dispose();
    super.dispose();
  }

  void _attachRepoListener(RecommendationRepository repo) {
    if (repo is Listenable) {
      (repo as Listenable).addListener(_onRepositoryChanged);
    }
  }

  void _detachRepoListener(RecommendationRepository repo) {
    if (repo is Listenable) {
      (repo as Listenable).removeListener(_onRepositoryChanged);
    }
  }

  void _onRepositoryChanged() {
    if (!mounted) return;
    setState(() {
      _suggestions = widget.recommendationRepository
          .getInitialRecommendations();
      if (widget.recommendationRepository is ApiRecommendationRepository) {
        final apiRepo =
            widget.recommendationRepository as ApiRecommendationRepository;
        _isRefreshing = apiRepo.isLoading;
        _loadError = apiRepo.errorMessage;
      }
    });
  }

  Future<void> _refresh() async {
    if (_isRefreshing) return;
    setState(() {
      _isRefreshing = true;
      _loadError = null;
    });
    try {
      final fetched = await widget.recommendationRepository
          .fetchRecommendations();
      if (!mounted) return;
      setState(() {
        _suggestions = fetched;
        _isRefreshing = false;
        if (widget.recommendationRepository is ApiRecommendationRepository) {
          _loadError =
              (widget.recommendationRepository as ApiRecommendationRepository)
                  .errorMessage;
        }
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _isRefreshing = false;
        _loadError = 'Could not refresh researcher recommendations.';
      });
    }
  }

  Future<void> _changePage(int page) async {
    final repo = widget.recommendationRepository;
    if (repo is! ApiRecommendationRepository || _isRefreshing) return;
    await repo.fetchRecommendationsPage(page);
  }

  List<WiseRecommendation> _filteredSuggestions(DateTime now) {
    final q = _query.trim().toLowerCase();
    return _suggestions
        .where((rec) {
          if (rec.isArchivedFromFeedAt(now)) return false;
          if (_categoryFilter != null && rec.category != _categoryFilter) {
            return false;
          }
          if (!widget.decisionRepository.matchesFilter(
            rec,
            _statusFilter,
            now,
          )) {
            return false;
          }
          if (q.isEmpty) return true;
          return rec.recommendationCode.toLowerCase().contains(q) ||
              rec.title.toLowerCase().contains(q) ||
              rec.underlyingSymbol.toLowerCase().contains(q) ||
              rec.description.toLowerCase().contains(q);
        })
        .toList(growable: false);
  }

  AppStatusVariant _effectiveStateVariant(SuggestionEffectiveState state) {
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

  void _openDetail(WiseRecommendation recommendation) {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => RecommendationDetailScreen(
          recommendation: recommendation,
          recommendationRepository: widget.recommendationRepository,
          decisionRepository: widget.decisionRepository,
          brokerRepository: widget.brokerRepository,
          orderRepository: widget.orderRepository,
          onOpenAccount: widget.onOpenAccount,
          onOpenOrders: widget.onOpenTrades,
          clock: widget.clock,
        ),
      ),
    );
  }

  int _columnCount(BuildContext context, double width) {
    final screenType = AppBreakpoints.getScreenType(
      MediaQuery.sizeOf(context).width,
    );
    if (screenType == AppScreenType.mobile) return 1;
    if (screenType == AppScreenType.desktop) {
      if (width >= 1080) return 4;
      if (width >= 660) return 3;
    }
    return width >= 430 ? 2 : 1;
  }

  void _resetFilters() {
    _searchController.clear();
    setState(() {
      _query = '';
      _categoryFilter = null;
      _statusFilter = SuggestionFilter.all;
    });
  }

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;
    final now = (widget.clock ?? DateTime.now)();

    final listenables = <Listenable>[
      widget.decisionRepository,
      if (widget.orderRepository != null) widget.orderRepository!,
    ];

    return ListenableBuilder(
      listenable: Listenable.merge(listenables),
      builder: (context, _) {
        final filtered = _filteredSuggestions(now);

        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (_loadError != null) ...[
              AppFeedbackBanner(
                title: 'Refresh Unavailable',
                message: _loadError!,
                variant: AppFeedbackVariant.warning,
                action: AppButton(
                  text: 'Retry',
                  variant: AppButtonVariant.outlined,
                  size: AppButtonSize.small,
                  onPressed: _refresh,
                ),
              ),
              const SizedBox(height: AppSpacing.s12),
            ],
            AppCard(
              padding: const EdgeInsets.all(AppSpacing.s12),
              header: AppSectionHeader(
                title: 'Recommendations (${filtered.length})',
                trailing: AppIconButton(
                  icon: const Icon(Icons.refresh_rounded),
                  variant: AppIconButtonVariant.outlined,
                  size: AppButtonSize.small,
                  tooltip: 'Refresh recommendations',
                  semanticsLabel: 'Refresh recommendations',
                  enabled: !_isRefreshing,
                  onPressed: _refresh,
                ),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  if (_isRefreshing) ...[
                    const LinearProgressIndicator(minHeight: 2),
                    const SizedBox(height: AppSpacing.s8),
                  ],
                  LayoutBuilder(
                    builder: (context, constraints) {
                      final searchField = AppSearchTextField(
                        controller: _searchController,
                        hintText: 'Search name, symbol, or code...',
                        semanticsLabel: 'Search recommendations',
                        onChanged: (value) => setState(() => _query = value),
                        onCleared: () => setState(() => _query = ''),
                      );
                      final statusPills = Wrap(
                        spacing: AppSpacing.s8,
                        runSpacing: AppSpacing.s4,
                        children: [
                          for (final filter in SuggestionFilter.values)
                            _SuggestionFilterPill(
                              label: filter.label,
                              selected: _statusFilter == filter,
                              semanticsLabel:
                                  'Filter recommendations by ${filter.label}',
                              onTap: () =>
                                  setState(() => _statusFilter = filter),
                            ),
                        ],
                      );
                      final categoryPills = Wrap(
                        spacing: AppSpacing.s8,
                        runSpacing: AppSpacing.s4,
                        children: [
                          _SuggestionFilterPill(
                            label: 'All Instruments',
                            selected: _categoryFilter == null,
                            semanticsLabel:
                                'Filter by all instrument categories',
                            onTap: () => setState(() => _categoryFilter = null),
                          ),
                          for (final cat in RecommendationCategory.values)
                            _SuggestionFilterPill(
                              label: cat.label,
                              selected: _categoryFilter == cat,
                              semanticsLabel: 'Filter by ${cat.label}',
                              onTap: () =>
                                  setState(() => _categoryFilter = cat),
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
                                statusPills,
                              ],
                            ),
                            const SizedBox(height: AppSpacing.s8),
                            categoryPills,
                          ],
                        );
                      }

                      return Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          searchField,
                          const SizedBox(height: AppSpacing.s8),
                          statusPills,
                          const SizedBox(height: AppSpacing.s8),
                          categoryPills,
                        ],
                      );
                    },
                  ),
                  const SizedBox(height: AppSpacing.s12),
                  if (widget.recommendationRepository
                      case final ApiRecommendationRepository repo)
                    if (repo.totalPages > 1)
                      Wrap(
                        spacing: 8,
                        crossAxisAlignment: WrapCrossAlignment.center,
                        children: [
                          IconButton(
                            tooltip: 'Previous recommendations page',
                            onPressed: !_isRefreshing && repo.currentPage > 1
                                ? () => _changePage(repo.currentPage - 1)
                                : null,
                            icon: const Icon(Icons.chevron_left),
                          ),
                          Text(
                            'Page ${repo.currentPage} of ${repo.totalPages} (${repo.totalCount} total)',
                          ),
                          IconButton(
                            tooltip: 'Next recommendations page',
                            onPressed:
                                !_isRefreshing &&
                                    repo.currentPage < repo.totalPages
                                ? () => _changePage(repo.currentPage + 1)
                                : null,
                            icon: const Icon(Icons.chevron_right),
                          ),
                          const Text(
                            'Search and personal status filters apply to the current page.',
                          ),
                        ],
                      ),
                  if (filtered.isEmpty && _isRefreshing)
                    LayoutBuilder(
                      builder: (context, constraints) {
                        final cols = _columnCount(
                          context,
                          constraints.maxWidth,
                        );
                        return Row(
                          children: [
                            for (var c = 0; c < cols; c++) ...[
                              if (c > 0) const SizedBox(width: AppSpacing.s12),
                              const Expanded(
                                child: AppCardSkeleton(height: 152),
                              ),
                            ],
                          ],
                        );
                      },
                    )
                  else if (filtered.isEmpty)
                    AppEmptyState(
                      icon: const Icon(Icons.lightbulb_outline_rounded),
                      title: 'No Matching Recommendations',
                      description: 'No recommendations match the selected filters or search query.',
                      action: AppButton(
                        text: 'Reset Filters',
                        variant: AppButtonVariant.outlined,
                        size: AppButtonSize.small,
                        onPressed: _resetFilters,
                      ),
                    )
                  else
                    LayoutBuilder(
                      builder: (context, constraints) {
                        final columnCount = _columnCount(
                          context,
                          constraints.maxWidth,
                        );

                        if (columnCount == 1) {
                          return ListView.separated(
                            shrinkWrap: true,
                            physics: const NeverScrollableScrollPhysics(),
                            itemCount: filtered.length,
                            separatorBuilder: (_, _) =>
                                const SizedBox(height: AppSpacing.s8),
                            itemBuilder: (context, index) {
                              final rec = filtered[index];
                              final state = widget.decisionRepository
                                  .resolveState(rec, now);
                              return _SuggestionListingCard(
                                recommendation: rec,
                                effectiveState: state,
                                stateVariant: _effectiveStateVariant(state),
                                palette: palette,
                                onViewDetails: () => _openDetail(rec),
                              );
                            },
                          );
                        }

                        const double fixedCardHeight = 152.0;
                        final rows = <Widget>[];
                        for (var i = 0; i < filtered.length; i += columnCount) {
                          final rowChildren = <Widget>[];
                          for (var col = 0; col < columnCount; col++) {
                            if (col > 0) {
                              rowChildren.add(
                                const SizedBox(width: AppSpacing.s12),
                              );
                            }
                            final itemIndex = i + col;
                            if (itemIndex < filtered.length) {
                              final rec = filtered[itemIndex];
                              final state = widget.decisionRepository
                                  .resolveState(rec, now);
                              rowChildren.add(
                                Expanded(
                                  child: SizedBox(
                                    height: fixedCardHeight,
                                    child: _SuggestionListingCard(
                                      recommendation: rec,
                                      effectiveState: state,
                                      stateVariant: _effectiveStateVariant(
                                        state,
                                      ),
                                      palette: palette,
                                      onViewDetails: () => _openDetail(rec),
                                    ),
                                  ),
                                ),
                              );
                            } else {
                              // Preserve the grid geometry in a partial last row.
                              rowChildren.add(
                                const Expanded(child: SizedBox.shrink()),
                              );
                            }
                          }

                          rows.add(
                            Row(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: rowChildren,
                            ),
                          );
                          if (i + columnCount < filtered.length) {
                            rows.add(const SizedBox(height: AppSpacing.s12));
                          }
                        }

                        return Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: rows,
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

class _SuggestionListingCard extends StatelessWidget {
  const _SuggestionListingCard({
    required this.recommendation,
    required this.effectiveState,
    required this.stateVariant,
    required this.palette,
    required this.onViewDetails,
  });

  final WiseRecommendation recommendation;
  final SuggestionEffectiveState effectiveState;
  final AppStatusVariant stateVariant;
  final AppColorPalette palette;
  final VoidCallback onViewDetails;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final semantic = theme.extension<AppSemanticColors>();
    final directionColor = switch (recommendation.strategyType) {
      RecommendationStrategyType.bearish =>
        semantic?.negative ?? const Color(0xFFDC2626),
      RecommendationStrategyType.bullish =>
        semantic?.positive ?? const Color(0xFF16A34A),
      RecommendationStrategyType.neutral ||
      RecommendationStrategyType.custom => palette.textSecondary,
    };
    final legCount = recommendation.resolvedLegCount;
    final legLabel = '$legCount ${legCount == 1 ? 'leg' : 'legs'}';

    return Semantics(
      button: true,
      label:
          '${recommendation.displayTitle}, ${recommendation.recommendationCode}, ${effectiveState.label}',
      child: Material(
        color: palette.surfaceSubtle,
        shape: RoundedRectangleBorder(
          borderRadius: AppRadius.mediumAll,
          side: BorderSide(color: palette.border),
        ),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onViewDetails,
          child: Padding(
            padding: const EdgeInsets.all(AppSpacing.s12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Expanded(
                          child: Text(
                            recommendation.displayTitle,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: theme.textTheme.titleSmall?.copyWith(
                              color: palette.textPrimary,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                        ),
                        const SizedBox(width: AppSpacing.s8),
                        AppStatusBadge(
                          label: effectiveState.label,
                          variant: stateVariant,
                        ),
                      ],
                    ),
                    const SizedBox(height: AppSpacing.s4),
                    Row(
                      children: [
                        Expanded(
                          child: Row(
                            children: [
                              Flexible(
                                child: Text(
                                  recommendation.recommendationCode,
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: theme.textTheme.labelSmall?.copyWith(
                                    color: palette.textSecondary,
                                    fontWeight: FontWeight.w600,
                                  ),
                                ),
                              ),
                              Flexible(
                                child: Text(
                                  ' · ${recommendation.category.label}',
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: theme.textTheme.labelSmall?.copyWith(
                                    color: palette.textSecondary,
                                    fontWeight: FontWeight.w500,
                                  ),
                                ),
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(width: AppSpacing.s8),
                        AppStatusBadge(
                          label: recommendation.isLocked ? 'PREMIUM' : 'FREE',
                          variant: recommendation.isLocked
                              ? AppStatusVariant.warning
                              : AppStatusVariant.success,
                        ),
                      ],
                    ),
                    const SizedBox(height: AppSpacing.s8),
                    // Single compact meta line instead of two wrapping chip rows.
                    Text.rich(
                      TextSpan(
                        children: [
                          TextSpan(
                            text: recommendation.directionSummary,
                            style: theme.textTheme.labelSmall?.copyWith(
                              color: directionColor,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                          TextSpan(
                            text:
                                ' · $legLabel · ${recommendation.riskLevel.label} risk',
                            style: theme.textTheme.labelSmall?.copyWith(
                              color: palette.textSecondary,
                              fontWeight: FontWeight.w500,
                            ),
                          ),
                        ],
                      ),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                  ],
                ),
                Row(
                  children: [
                    Expanded(
                      child: Text(
                        recommendation.expiryDate == null
                            ? recommendation.validity.label
                            : 'Valid until ${recommendation.expiryDate}',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: theme.textTheme.labelSmall?.copyWith(
                          color: palette.textMuted,
                        ),
                      ),
                    ),
                    const SizedBox(width: AppSpacing.s8),
                    AppButton(
                      text: 'View Details',
                      variant: AppButtonVariant.outlined,
                      size: AppButtonSize.small,
                      onPressed: onViewDetails,
                    ),
                  ],
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _SuggestionFilterPill extends StatelessWidget {
  const _SuggestionFilterPill({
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
    final isDark = Theme.of(context).brightness == Brightness.dark;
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
              style: Theme.of(context).textTheme.labelMedium?.copyWith(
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
