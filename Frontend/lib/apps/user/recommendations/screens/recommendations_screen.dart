import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../data/recommendation_repository.dart';
import '../models/recommendation_models.dart';
import 'recommendation_detail_screen.dart';

enum _RecommendationLifecycleFilter {
  all('All Ideas'),
  actionable('Active / Published'),
  historical('Historical / Closed'),
  multiLeg('Multi-Leg');

  const _RecommendationLifecycleFilter(this.label);

  final String label;
}

/// Full WiseInvestor Research & Recommendations directory with search,
/// asset-category filters, lifecycle (active vs historical) filters, and
/// detail + Trade handoff navigation.
class RecommendationsScreen extends StatefulWidget {
  const RecommendationsScreen({
    super.key,
    required this.recommendationRepository,
    required this.onLoadIntoTrade,
  });

  final RecommendationRepository recommendationRepository;
  final ValueChanged<WiseRecommendation> onLoadIntoTrade;

  @override
  State<RecommendationsScreen> createState() => _RecommendationsScreenState();
}

class _RecommendationsScreenState extends State<RecommendationsScreen> {
  final TextEditingController _searchController = TextEditingController();

  late List<WiseRecommendation> _recommendations;
  String _query = '';
  RecommendationCategory? _categoryFilter;
  _RecommendationLifecycleFilter _lifecycleFilter =
      _RecommendationLifecycleFilter.all;
  bool _isRefreshing = false;
  String? _loadError;

  @override
  void initState() {
    super.initState();
    _recommendations = widget.recommendationRepository
        .getInitialRecommendations();
  }

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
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
        _recommendations = fetched;
        _isRefreshing = false;
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _isRefreshing = false;
        _loadError = 'Could not refresh demonstration research ideas.';
      });
    }
  }

  List<WiseRecommendation> _filteredRecommendations() {
    final q = _query.trim().toLowerCase();
    return _recommendations
        .where((rec) {
          if (_categoryFilter != null && rec.category != _categoryFilter) {
            return false;
          }
          final matchesLifecycle = switch (_lifecycleFilter) {
            _RecommendationLifecycleFilter.all => true,
            _RecommendationLifecycleFilter.actionable =>
              rec.status.isActionable,
            _RecommendationLifecycleFilter.historical =>
              !rec.status.isActionable,
            _RecommendationLifecycleFilter.multiLeg => rec.isMultiLegStrategy,
          };
          if (!matchesLifecycle) return false;
          if (q.isEmpty) return true;
          return rec.recommendationCode.toLowerCase().contains(q) ||
              rec.title.toLowerCase().contains(q) ||
              rec.underlyingSymbol.toLowerCase().contains(q) ||
              rec.description.toLowerCase().contains(q);
        })
        .toList(growable: false);
  }

  AppStatusVariant _statusVariant(RecommendationStatus status) {
    return switch (status) {
      RecommendationStatus.active ||
      RecommendationStatus.published => AppStatusVariant.success,
      RecommendationStatus.completed => AppStatusVariant.info,
      RecommendationStatus.paused => AppStatusVariant.warning,
      RecommendationStatus.expired ||
      RecommendationStatus.withdrawn => AppStatusVariant.neutral,
    };
  }

  void _openDetail(WiseRecommendation recommendation) {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => RecommendationDetailScreen(
          recommendation: recommendation,
          onLoadIntoTrade: (selected) {
            if (mounted) {
              Navigator.of(context).pop();
            }
            widget.onLoadIntoTrade(selected);
          },
        ),
      ),
    );
  }

  void _resetFilters() {
    _searchController.clear();
    setState(() {
      _query = '';
      _categoryFilter = null;
      _lifecycleFilter = _RecommendationLifecycleFilter.all;
    });
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;
    final filtered = _filteredRecommendations();

    return Scaffold(
      appBar: AppBar(
        title: const Text('Research & Recommendations'),
        actions: [
          Padding(
            padding: const EdgeInsets.only(right: AppSpacing.s8),
            child: AppIconButton(
              icon: _isRefreshing
                  ? SizedBox(
                      width: 16,
                      height: 16,
                      child: CircularProgressIndicator(
                        strokeWidth: 2,
                        valueColor: AlwaysStoppedAnimation<Color>(
                          theme.colorScheme.primary,
                        ),
                      ),
                    )
                  : const Icon(Icons.refresh_rounded),
              variant: AppIconButtonVariant.outlined,
              size: AppButtonSize.small,
              tooltip: 'Refresh demo research ideas',
              semanticsLabel: 'Refresh demo research ideas',
              onPressed: _isRefreshing ? null : _refresh,
            ),
          ),
        ],
      ),
      body: LayoutBuilder(
        builder: (context, constraints) {
          final screenType = AppBreakpoints.getScreenType(
            MediaQuery.sizeOf(context).width,
          );
          final hPad = screenType == AppScreenType.mobile
              ? AppSpacing.s16
              : AppSpacing.s24;

          return SingleChildScrollView(
            padding: EdgeInsets.symmetric(
              horizontal: hPad,
              vertical: AppSpacing.s24,
            ),
            child: Align(
              alignment: Alignment.topCenter,
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 1040),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    const AppFeedbackBanner(
                      title: 'DEMO RESEARCH SAMPLE — NOT LIVE ADVISORY',
                      message: 'These recommendations are deterministic demonstration samples showing active, multi-leg, completed, and withdrawn research states. They do not represent live financial advice or guaranteed returns.',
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
                        title:
                            'WiseInvestor Research Directory (${filtered.length})',
                        subtitle: 'Search and filter by asset category, strategy structure, or historical status',
                        trailing: const AppStatusBadge(
                          label: 'Demo Research',
                          variant: AppStatusVariant.info,
                        ),
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          AppSearchTextField(
                            controller: _searchController,
                            hintText: 'Search by symbol, title, or code (e.g. NIFTY, RELIANCE, REC-DEMO-105)...',
                            semanticsLabel: 'Search recommendations',
                            onChanged: (value) =>
                                setState(() => _query = value),
                            onCleared: () => setState(() => _query = ''),
                          ),
                          const SizedBox(height: AppSpacing.s12),
                          Wrap(
                            spacing: AppSpacing.s8,
                            runSpacing: AppSpacing.s8,
                            children: [
                              _RecFilterPill(
                                label: 'All Categories',
                                selected: _categoryFilter == null,
                                semanticsLabel:
                                    'Filter recommendations by All Categories',
                                onTap: () =>
                                    setState(() => _categoryFilter = null),
                              ),
                              for (final cat in RecommendationCategory.values)
                                _RecFilterPill(
                                  label: cat.label,
                                  selected: _categoryFilter == cat,
                                  semanticsLabel:
                                      'Filter recommendations by ${cat.label} category',
                                  onTap: () =>
                                      setState(() => _categoryFilter = cat),
                                ),
                            ],
                          ),
                          const SizedBox(height: AppSpacing.s8),
                          Wrap(
                            spacing: AppSpacing.s8,
                            runSpacing: AppSpacing.s8,
                            children: [
                              for (final lf
                                  in _RecommendationLifecycleFilter.values)
                                _RecFilterPill(
                                  label: lf.label,
                                  selected: _lifecycleFilter == lf,
                                  semanticsLabel:
                                      'Filter recommendations by ${lf.label}',
                                  onTap: () =>
                                      setState(() => _lifecycleFilter = lf),
                                ),
                            ],
                          ),
                          const SizedBox(height: AppSpacing.s16),
                          if (filtered.isEmpty)
                            AppEmptyState(
                              icon: const Icon(Icons.analytics_outlined),
                              title: 'No Matching Recommendations',
                              description: 'No demonstration research ideas match your current search or filter selection.',
                              action: AppButton(
                                text: 'Reset filters',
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
                                return _RecommendationDirectoryCard(
                                  recommendation: rec,
                                  palette: palette,
                                  statusVariant: _statusVariant(rec.status),
                                  onTap: () => _openDetail(rec),
                                );
                              },
                            ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
          );
        },
      ),
    );
  }
}

class _RecommendationDirectoryCard extends StatelessWidget {
  const _RecommendationDirectoryCard({
    required this.recommendation,
    required this.palette,
    required this.statusVariant,
    required this.onTap,
  });

  final WiseRecommendation recommendation;
  final AppColorPalette palette;
  final AppStatusVariant statusVariant;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final entryText =
        recommendation.entryZoneMin != null &&
            recommendation.entryZoneMax != null
        ? '${InrFormatter.format(recommendation.entryZoneMin!)} - ${InrFormatter.format(recommendation.entryZoneMax!)}'
        : 'Per-leg entry ranges';

    return Semantics(
      button: true,
      label:
          '${recommendation.title}, ${recommendation.recommendationCode}, ${recommendation.status.label}',
      child: Material(
        color: palette.surfaceSubtle,
        shape: RoundedRectangleBorder(
          borderRadius: AppRadius.mediumAll,
          side: BorderSide(color: palette.border),
        ),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onTap,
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
                      '${recommendation.underlyingSymbol} • ${recommendation.recommendationCode}',
                      style: theme.textTheme.labelMedium?.copyWith(
                        color: palette.interactiveLink,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                    AppStatusBadge(
                      label: recommendation.status.label,
                      variant: statusVariant,
                    ),
                    AppStatusBadge(
                      label: recommendation.category.label,
                      variant: AppStatusVariant.neutral,
                    ),
                    AppStatusBadge(
                      label: recommendation.strategyType.label,
                      variant:
                          recommendation.strategyType ==
                              RecommendationStrategyType.bearish
                          ? AppStatusVariant.danger
                          : (recommendation.strategyType ==
                                    RecommendationStrategyType.bullish
                                ? AppStatusVariant.success
                                : AppStatusVariant.neutral),
                    ),
                    if (!recommendation.status.isActionable)
                      const AppStatusBadge(
                        label: 'Historical / Closed',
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
                const SizedBox(height: AppSpacing.s4),
                Text(
                  recommendation.description,
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: palette.textSecondary,
                  ),
                ),
                const SizedBox(height: AppSpacing.s12),
                Wrap(
                  spacing: AppSpacing.s16,
                  runSpacing: AppSpacing.s4,
                  children: [
                    _DirMetric(label: 'Entry Zone', value: entryText),
                    if (recommendation.targetValue != null)
                      _DirMetric(
                        label: 'Target',
                        value: InrFormatter.format(recommendation.targetValue!),
                      ),
                    if (recommendation.stopLossValue != null)
                      _DirMetric(
                        label: 'Stop-Loss',
                        value: InrFormatter.format(
                          recommendation.stopLossValue!,
                        ),
                      ),
                    _DirMetric(
                      label: 'Legs',
                      value: '${recommendation.legs.length}',
                    ),
                    _DirMetric(
                      label: 'Risk',
                      value: recommendation.riskLevel.label,
                    ),
                    if (recommendation.closedAt != null)
                      _DirMetric(
                        label: 'Closed',
                        value: InrFormatter.formatDate(
                          recommendation.closedAt!,
                        ),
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
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    return Text.rich(
      TextSpan(
        children: [
          TextSpan(
            text: '$label: ',
            style: theme.textTheme.labelSmall?.copyWith(
              color: palette.textSecondary,
            ),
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

class _RecFilterPill extends StatelessWidget {
  const _RecFilterPill({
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
