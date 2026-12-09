import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../shared/broker_boundary.dart';
import '../../trading/data/order_repository.dart';
import '../data/api_recommendation_repository.dart';
import '../data/recommendation_repository.dart';
import '../data/suggestion_decision_repository.dart';
import '../models/recommendation_models.dart';
import 'recommendation_detail_screen.dart';

/// Embeddable Suggestions directory body used by both the `Suggestions` main
/// navigation tab and the push-routed [RecommendationsScreen].
///
/// Listing cards display a concise strategy summary and a `View Details` action.
/// Accept/Decline actions are intentionally placed only inside
/// [RecommendationDetailScreen] after full strategy review.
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

  List<WiseRecommendation> _filteredSuggestions(DateTime now) {
    final q = _query.trim().toLowerCase();
    return _suggestions
        .where((rec) {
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
              const SizedBox(height: AppSpacing.s16),
            ],
            AppCard(
              padding: const EdgeInsets.all(AppSpacing.s12),
              header: AppSectionHeader(
                title: 'Recommendations (${filtered.length})',
                trailing: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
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
                      tooltip: 'Refresh recommendations',
                      semanticsLabel: 'Refresh recommendations',
                      onPressed: _isRefreshing ? null : _refresh,
                    ),
                  ],
                ),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  if (_isRefreshing) ...[
                    const LinearProgressIndicator(minHeight: 2),
                    const SizedBox(height: AppSpacing.s8),
                  ],
                  AppSearchTextField(
                    controller: _searchController,
                    hintText: 'Search name, symbol, or code...',
                    semanticsLabel: 'Search recommendations',
                    onChanged: (value) => setState(() => _query = value),
                    onCleared: () => setState(() => _query = ''),
                  ),
                  const SizedBox(height: AppSpacing.s8),
                  Wrap(
                    spacing: AppSpacing.s8,
                    runSpacing: AppSpacing.s8,
                    children: [
                      for (final filter in SuggestionFilter.values)
                        _SuggestionFilterPill(
                          label: filter.label,
                          selected: _statusFilter == filter,
                          semanticsLabel:
                              'Filter recommendations by ${filter.label}',
                          onTap: () => setState(() => _statusFilter = filter),
                        ),
                    ],
                  ),
                  const SizedBox(height: AppSpacing.s8),
                  Wrap(
                    spacing: AppSpacing.s8,
                    runSpacing: AppSpacing.s8,
                    children: [
                      _SuggestionFilterPill(
                        label: 'All Instruments',
                        selected: _categoryFilter == null,
                        semanticsLabel: 'Filter by all instrument categories',
                        onTap: () => setState(() => _categoryFilter = null),
                      ),
                      for (final cat in RecommendationCategory.values)
                        _SuggestionFilterPill(
                          label: cat.label,
                          selected: _categoryFilter == cat,
                          semanticsLabel: 'Filter by ${cat.label}',
                          onTap: () => setState(() => _categoryFilter = cat),
                        ),
                    ],
                  ),
                  const SizedBox(height: AppSpacing.s12),
                  if (filtered.isEmpty)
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
                        final screenType = AppBreakpoints.getScreenType(
                          MediaQuery.sizeOf(context).width,
                        );
                        final columnCount = switch (screenType) {
                          AppScreenType.desktop =>
                            constraints.maxWidth >= 660
                                ? 3
                                : (constraints.maxWidth >= 430 ? 2 : 1),
                          AppScreenType.tablet =>
                            constraints.maxWidth >= 430 ? 2 : 1,
                          AppScreenType.mobile => 1,
                        };

                        if (columnCount == 1) {
                          return ListView.separated(
                            shrinkWrap: true,
                            physics: const NeverScrollableScrollPhysics(),
                            itemCount: filtered.length,
                            separatorBuilder: (_, _) =>
                                const SizedBox(height: AppSpacing.s12),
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
                                  child: _SuggestionListingCard(
                                    recommendation: rec,
                                    effectiveState: state,
                                    stateVariant: _effectiveStateVariant(state),
                                    palette: palette,
                                    onViewDetails: () => _openDetail(rec),
                                  ),
                                ),
                              );
                            } else {
                              rowChildren.add(
                                const Expanded(child: SizedBox.shrink()),
                              );
                            }
                          }

                          rows.add(
                            IntrinsicHeight(
                              child: Row(
                                crossAxisAlignment: CrossAxisAlignment.stretch,
                                children: rowChildren,
                              ),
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
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Text(
                                recommendation.displayTitle,
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: theme.textTheme.titleSmall?.copyWith(
                                  color: palette.textPrimary,
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                              const SizedBox(height: 2),
                              Text(
                                recommendation.recommendationCode,
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: theme.textTheme.labelSmall?.copyWith(
                                  color: palette.textSecondary,
                                  fontWeight: FontWeight.w500,
                                ),
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(width: AppSpacing.s8),
                        AppStatusBadge(
                          label: effectiveState.label,
                          variant: stateVariant,
                        ),
                      ],
                    ),
                    const SizedBox(height: AppSpacing.s8),
                    Wrap(
                      spacing: AppSpacing.s8,
                      runSpacing: AppSpacing.s4,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: [
                        AppStatusBadge(
                          label: recommendation.directionSummary,
                          variant:
                              recommendation.strategyType ==
                                  RecommendationStrategyType.bearish
                              ? AppStatusVariant.danger
                              : AppStatusVariant.success,
                        ),
                        AppStatusBadge(
                          label: recommendation.category.label,
                          variant: AppStatusVariant.neutral,
                        ),
                        AppStatusBadge(
                          label: recommendation.isLocked ? 'PREMIUM' : 'FREE',
                          variant: recommendation.isLocked
                              ? AppStatusVariant.warning
                              : AppStatusVariant.success,
                        ),
                      ],
                    ),
                    const SizedBox(height: AppSpacing.s12),
                  ],
                ),
                SizedBox(
                  width: double.infinity,
                  child: Wrap(
                    spacing: AppSpacing.s8,
                    runSpacing: AppSpacing.s8,
                    alignment: WrapAlignment.spaceBetween,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: [
                      Text(
                        recommendation.expiryDate == null
                            ? recommendation.validity.label
                            : 'Valid until ${recommendation.expiryDate}',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: theme.textTheme.labelSmall?.copyWith(
                          color: palette.textMuted,
                        ),
                      ),
                      AppButton(
                        text: 'View Details',
                        variant: AppButtonVariant.outlined,
                        size: AppButtonSize.small,
                        icon: const Icon(Icons.visibility_outlined, size: 14),
                        onPressed: onViewDetails,
                      ),
                    ],
                  ),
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
