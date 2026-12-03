import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../data/suggestion_decision_repository.dart';
import '../models/recommendation_models.dart';

/// Dashboard card displaying the latest 3–5 researcher-published suggestions
/// with a `View All Suggestions` entry point.
class RecommendationsPreviewSection extends StatelessWidget {
  const RecommendationsPreviewSection({
    super.key,
    required this.recommendations,
    required this.onSelectRecommendation,
    this.decisionRepository,
    this.onViewAll,
    this.maxItems = 5,
    this.isLoading = false,
    this.errorMessage,
    this.clock,
  });

  final List<WiseRecommendation> recommendations;
  final ValueChanged<WiseRecommendation> onSelectRecommendation;
  final SuggestionDecisionRepository? decisionRepository;
  final VoidCallback? onViewAll;
  final int maxItems;
  final bool isLoading;
  final String? errorMessage;
  final DateTime Function()? clock;

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;
    final now = (clock ?? DateTime.now)();

    final displayed = recommendations.take(maxItems).toList(growable: false);

    return AppCard(
      header: AppSectionHeader(
        title: 'Latest Suggestions',
        subtitle: 'Researcher-published strategy & equity suggestions',
        trailing: widgetOrNull(context),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          if (isLoading) ...[
            const LinearProgressIndicator(),
            const SizedBox(height: AppSpacing.s12),
          ],
          if (errorMessage != null) ...[
            AppFeedbackBanner(
              title: 'Suggestions Unavailable',
              message: errorMessage!,
              variant: AppFeedbackVariant.warning,
            ),
            const SizedBox(height: AppSpacing.s12),
          ],
          if (displayed.isEmpty)
            const AppEmptyState(
              icon: Icon(Icons.lightbulb_outline_rounded),
              title: 'No Published Suggestions',
              description: 'Researcher-published suggestions will appear here when available.',
              padding: EdgeInsets.symmetric(vertical: AppSpacing.s24),
            )
          else
            ListView.separated(
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              itemCount: displayed.length,
              separatorBuilder: (_, _) =>
                  const SizedBox(height: AppSpacing.s12),
              itemBuilder: (context, index) {
                final rec = displayed[index];
                final effectiveState = decisionRepository?.resolveState(
                  rec,
                  now,
                );
                return _SuggestionPreviewTile(
                  recommendation: rec,
                  effectiveState: effectiveState,
                  palette: palette,
                  onTap: () => onSelectRecommendation(rec),
                );
              },
            ),
        ],
      ),
    );
  }

  Widget? widgetOrNull(BuildContext context) {
    if (onViewAll == null) return null;
    return AppButton(
      text: 'View All Suggestions',
      variant: AppButtonVariant.text,
      size: AppButtonSize.small,
      onPressed: onViewAll,
    );
  }
}

class _SuggestionPreviewTile extends StatelessWidget {
  const _SuggestionPreviewTile({
    required this.recommendation,
    required this.effectiveState,
    required this.palette,
    required this.onTap,
  });

  final WiseRecommendation recommendation;
  final SuggestionEffectiveState? effectiveState;
  final AppColorPalette palette;
  final VoidCallback onTap;

  AppStatusVariant _stateVariant() {
    if (effectiveState != null) {
      return switch (effectiveState!) {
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
    return switch (recommendation.status) {
      RecommendationStatus.active ||
      RecommendationStatus.published => AppStatusVariant.success,
      RecommendationStatus.completed => AppStatusVariant.info,
      RecommendationStatus.paused => AppStatusVariant.warning,
      RecommendationStatus.expired => AppStatusVariant.neutral,
      RecommendationStatus.withdrawn => AppStatusVariant.danger,
    };
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final statusLabel = effectiveState?.label ?? recommendation.status.label;
    final entryMin = recommendation.effectiveEntryMin;
    final entryMax = recommendation.effectiveEntryMax;
    final entryText = entryMin != null && entryMax != null
        ? '${InrFormatter.format(entryMin)} - ${InrFormatter.format(entryMax)}'
        : (entryMin != null ? InrFormatter.format(entryMin) : 'See details');
    final target = recommendation.effectiveTarget;
    final sl = recommendation.effectiveStopLoss;

    return Semantics(
      button: true,
      label:
          '${recommendation.title}, ${recommendation.underlyingSymbol}, $statusLabel',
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
            padding: const EdgeInsets.all(AppSpacing.s12),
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
                      label: statusLabel,
                      variant: _stateVariant(),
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
                      label: recommendation.validity.label,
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
                const SizedBox(height: AppSpacing.s8),
                Wrap(
                  spacing: AppSpacing.s16,
                  runSpacing: AppSpacing.s4,
                  children: [
                    _MiniMetric(label: 'Entry', value: entryText),
                    if (target != null)
                      _MiniMetric(
                        label: 'Target',
                        value: InrFormatter.format(target),
                      ),
                    if (sl != null)
                      _MiniMetric(label: 'SL', value: InrFormatter.format(sl)),
                    _MiniMetric(
                      label: 'Risk',
                      value: recommendation.riskLevel.label,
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

class _MiniMetric extends StatelessWidget {
  const _MiniMetric({required this.label, required this.value});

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
