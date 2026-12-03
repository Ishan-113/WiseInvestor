import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../../shared/broker_boundary.dart';
import '../../trading/data/order_repository.dart';
import '../../trading/models/trading_models.dart';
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

  bool get _isDemoMode =>
      _suggestions.any((r) => r.isSimulatedDemo) ||
      (widget.orderRepository?.isSimulatedMode ?? false) ||
      widget.recommendationRepository is MockRecommendationRepository;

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
        _loadError = 'Could not refresh researcher suggestions.';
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

  SimulatedStrategyExecution? _latestExecutionFor(int recommendationId) {
    final execs =
        widget.orderRepository?.strategyExecutions
            .where((e) => e.recommendationId == recommendationId)
            .toList() ??
        const <SimulatedStrategyExecution>[];
    if (execs.isEmpty) return null;
    execs.sort((a, b) => b.initiatedAt.compareTo(a.initiatedAt));
    return execs.first;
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
    final isDemo = _isDemoMode;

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
            if (isDemo)
              const AppFeedbackBanner(
                title: 'DEMO SUGGESTIONS — NOT LIVE ADVISORY',
                message: 'Sample researcher-published suggestions illustrating single-leg and multi-leg workflows. Review details before accepting.',
                variant: AppFeedbackVariant.info,
              )
            else
              const AppFeedbackBanner(
                title: 'Researcher Suggestions',
                message: 'Strategies are defined completely by WiseInvestor researchers. Open any suggestion to inspect full legs and decide whether to accept or decline.',
                variant: AppFeedbackVariant.info,
              ),
            if (_loadError != null) ...[
              const SizedBox(height: AppSpacing.s16),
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
            ],
            const SizedBox(height: AppSpacing.s16),
            AppCard(
              header: AppSectionHeader(
                title: 'Suggestions (${filtered.length})',
                subtitle: 'Filter by lifecycle state or asset category. Open View Details to review full strategy legs.',
                trailing: AppIconButton(
                  icon: _isRefreshing
                      ? const SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.refresh_rounded),
                  variant: AppIconButtonVariant.outlined,
                  size: AppButtonSize.small,
                  tooltip: 'Refresh suggestions',
                  semanticsLabel: 'Refresh suggestions',
                  onPressed: _isRefreshing ? null : _refresh,
                ),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  if (_isRefreshing) ...[
                    const LinearProgressIndicator(),
                    const SizedBox(height: AppSpacing.s12),
                  ],
                  AppSearchTextField(
                    controller: _searchController,
                    hintText:
                        'Search by instrument, title, or suggestion code...',
                    semanticsLabel: 'Search suggestions',
                    onChanged: (value) => setState(() => _query = value),
                    onCleared: () => setState(() => _query = ''),
                  ),
                  const SizedBox(height: AppSpacing.s12),
                  Wrap(
                    spacing: AppSpacing.s8,
                    runSpacing: AppSpacing.s8,
                    children: [
                      for (final filter in SuggestionFilter.values)
                        _SuggestionFilterPill(
                          label: filter.label,
                          selected: _statusFilter == filter,
                          semanticsLabel:
                              'Filter suggestions by ${filter.label}',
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
                  const SizedBox(height: AppSpacing.s16),
                  if (filtered.isEmpty)
                    AppEmptyState(
                      icon: const Icon(Icons.lightbulb_outline_rounded),
                      title: _suggestions.isEmpty
                          ? 'No Suggestions Available'
                          : 'No Matching Suggestions',
                      description: _suggestions.isEmpty
                          ? 'Researcher-published investment and strategy suggestions will appear here.'
                          : 'No suggestions match the selected status or search query.',
                      action: _suggestions.isEmpty
                          ? AppButton(
                              text: 'Refresh',
                              variant: AppButtonVariant.outlined,
                              size: AppButtonSize.small,
                              onPressed: _refresh,
                            )
                          : AppButton(
                              text: 'Reset Filters',
                              variant: AppButtonVariant.outlined,
                              size: AppButtonSize.small,
                              onPressed: _resetFilters,
                            ),
                    )
                  else
                    ListView.separated(
                      shrinkWrap: true,
                      physics: const NeverScrollableScrollPhysics(),
                      itemCount: filtered.length,
                      separatorBuilder: (_, _) =>
                          const SizedBox(height: AppSpacing.s12),
                      itemBuilder: (context, index) {
                        final rec = filtered[index];
                        final state = widget.decisionRepository.resolveState(
                          rec,
                          now,
                        );
                        final exec = _latestExecutionFor(rec.id);

                        return _SuggestionListingCard(
                          recommendation: rec,
                          effectiveState: state,
                          stateVariant: _effectiveStateVariant(state),
                          latestExecution: exec,
                          palette: palette,
                          onViewDetails: () => _openDetail(rec),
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
    required this.latestExecution,
    required this.palette,
    required this.onViewDetails,
  });

  final WiseRecommendation recommendation;
  final SuggestionEffectiveState effectiveState;
  final AppStatusVariant stateVariant;
  final SimulatedStrategyExecution? latestExecution;
  final AppColorPalette palette;
  final VoidCallback onViewDetails;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final entryMin = recommendation.effectiveEntryMin;
    final entryMax = recommendation.effectiveEntryMax;
    final target = recommendation.effectiveTarget;
    final sl = recommendation.effectiveStopLoss;

    final entryText = entryMin != null && entryMax != null
        ? '${InrFormatter.format(entryMin)} - ${InrFormatter.format(entryMax)}'
        : (entryMin != null
              ? InrFormatter.format(entryMin)
              : (recommendation.isMultiLegStrategy
                    ? 'Multi-leg pricing in details'
                    : 'Market / see details'));

    final executionVariant = latestExecution == null
        ? AppStatusVariant.neutral
        : switch (latestExecution!.status) {
            StrategyExecutionStatus.completed => AppStatusVariant.success,
            StrategyExecutionStatus.failed => AppStatusVariant.danger,
            StrategyExecutionStatus.cancelled => AppStatusVariant.neutral,
            _ => AppStatusVariant.info,
          };

    return Semantics(
      button: true,
      label:
          '${recommendation.title}, ${recommendation.recommendationCode}, ${effectiveState.label}',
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
            padding: const EdgeInsets.all(AppSpacing.s16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Wrap(
                  spacing: AppSpacing.s8,
                  runSpacing: AppSpacing.s4,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Text(
                      '${recommendation.underlyingSymbol} (${recommendation.exchangeCode}) • ${recommendation.recommendationCode}',
                      style: theme.textTheme.labelMedium?.copyWith(
                        color: palette.interactiveLink,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                    AppStatusBadge(
                      label: effectiveState.label,
                      variant: stateVariant,
                    ),
                    if (latestExecution != null)
                      AppStatusBadge(
                        label: 'Execution: ${latestExecution!.status.label}',
                        variant: executionVariant,
                      ),
                    AppStatusBadge(
                      label: recommendation.directionSummary,
                      variant:
                          recommendation.strategyType ==
                              RecommendationStrategyType.bearish
                          ? AppStatusVariant.danger
                          : (recommendation.strategyType ==
                                    RecommendationStrategyType.bullish
                                ? AppStatusVariant.success
                                : AppStatusVariant.neutral),
                    ),
                    AppStatusBadge(
                      label:
                          '${recommendation.category.label} • ${recommendation.strategyType.label}',
                      variant: AppStatusVariant.neutral,
                    ),
                  ],
                ),
                const SizedBox(height: AppSpacing.s8),
                Text(
                  recommendation.title,
                  style: theme.textTheme.titleSmall?.copyWith(
                    color: palette.textPrimary,
                    fontWeight: FontWeight.w600,
                  ),
                ),
                if (recommendation.description.isNotEmpty) ...[
                  const SizedBox(height: AppSpacing.s4),
                  Text(
                    recommendation.description,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: theme.textTheme.bodySmall?.copyWith(
                      color: palette.textSecondary,
                    ),
                  ),
                ],
                const SizedBox(height: AppSpacing.s12),
                Wrap(
                  spacing: AppSpacing.s16,
                  runSpacing: AppSpacing.s4,
                  children: [
                    _DirMetric(label: 'Entry', value: entryText),
                    if (target != null)
                      _DirMetric(
                        label: 'Target',
                        value: InrFormatter.format(target),
                      ),
                    if (sl != null)
                      _DirMetric(
                        label: 'Stop-Loss',
                        value: InrFormatter.format(sl),
                      ),
                    if (recommendation.expiryDate != null)
                      _DirMetric(
                        label: 'Expiry',
                        value: recommendation.expiryDate!,
                      ),
                    _DirMetric(
                      label: 'Validity',
                      value: recommendation.validity.label,
                    ),
                    _DirMetric(
                      label: 'Risk',
                      value: recommendation.riskLevel.label,
                    ),
                    _DirMetric(
                      label: 'Legs',
                      value: '${recommendation.resolvedLegCount}',
                    ),
                  ],
                ),
                const SizedBox(height: AppSpacing.s12),
                Row(
                  mainAxisAlignment: MainAxisAlignment.end,
                  children: [
                    AppButton(
                      text: 'View Details',
                      variant: AppButtonVariant.outlined,
                      size: AppButtonSize.small,
                      icon: const Icon(Icons.visibility_outlined),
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

class _DirMetric extends StatelessWidget {
  const _DirMetric({required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    return Text.rich(
      TextSpan(
        children: [
          TextSpan(
            text: '$label: ',
            style: Theme.of(context).textTheme.labelSmall
                ?.copyWith(color: palette.textSecondary),
          ),
          TextSpan(
            text: value,
            style: AppTypography.financialNumber(
              fontSize: 12,
              fontWeight: FontWeight.w600,
              color: palette.textPrimary,
            ),
          ),
        ],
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
