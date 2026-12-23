import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../data/suggestion_decision_repository.dart';
import '../models/recommendation_models.dart';

/// Dashboard card displaying the latest 3–5 researcher-published recommendations
/// with a `View All Recommendations` entry point.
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
  final ValueChanged<WiseRecommendation>? onSelectRecommendation;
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

    final displayed = recommendations
        .where((rec) => !rec.isArchivedFromFeedAt(now))
        .take(maxItems)
        .toList(growable: false);

    return AppCard(
      showHeaderDivider: true,
      padding: const EdgeInsets.all(AppSpacing.s12),
      header: AppSectionHeader(
        title: 'Latest Recommendations',
        trailing: widgetOrNull(context),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          if (isLoading) ...[
            const LinearProgressIndicator(minHeight: 2),
            const SizedBox(height: AppSpacing.s8),
          ],
          if (errorMessage != null) ...[
            AppFeedbackBanner(
              title: 'Recommendations Unavailable',
              message: errorMessage!,
              variant: AppFeedbackVariant.warning,
            ),
            const SizedBox(height: AppSpacing.s8),
          ],
          if (displayed.isEmpty)
            const AppEmptyState(
              icon: Icon(Icons.lightbulb_outline_rounded),
              title: 'No Recommendations',
              description:
                  'Published recommendations will appear here when available.',
              padding: EdgeInsets.symmetric(vertical: AppSpacing.s16),
            )
          else
            LayoutBuilder(
              builder: (context, constraints) {
                final screenType = AppBreakpoints.getScreenType(
                  MediaQuery.sizeOf(context).width,
                );
                final useTwoColumns =
                    screenType != AppScreenType.mobile &&
                    constraints.maxWidth >= 440;

                if (!useTwoColumns) {
                  return ListView.separated(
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
                        onTap: onSelectRecommendation == null
                            ? null
                            : () => onSelectRecommendation?.call(rec),
                      );
                    },
                  );
                }

                final rows = <Widget>[];
                for (var i = 0; i < displayed.length; i += 2) {
                  final first = displayed[i];
                  final firstState = decisionRepository?.resolveState(
                    first,
                    now,
                  );
                  final second = i + 1 < displayed.length
                      ? displayed[i + 1]
                      : null;
                  final secondState = second != null
                      ? decisionRepository?.resolveState(second, now)
                      : null;

                  rows.add(
                    IntrinsicHeight(
                      child: Row(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          Expanded(
                            child: _SuggestionPreviewTile(
                              recommendation: first,
                              effectiveState: firstState,
                              palette: palette,
                              onTap: onSelectRecommendation == null
                                  ? null
                                  : () => onSelectRecommendation?.call(first),
                            ),
                          ),
                          const SizedBox(width: AppSpacing.s12),
                          Expanded(
                            child: second != null
                                ? _SuggestionPreviewTile(
                                    recommendation: second,
                                    effectiveState: secondState,
                                    palette: palette,
                                    onTap: onSelectRecommendation == null
                                        ? null
                                        : () => onSelectRecommendation?.call(
                                            second,
                                          ),
                                  )
                                : const SizedBox.shrink(),
                          ),
                        ],
                      ),
                    ),
                  );
                  if (i + 2 < displayed.length) {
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
    );
  }

  Widget? widgetOrNull(BuildContext context) {
    if (onViewAll == null) return null;
    return AppButton(
      text: 'View All Recommendations',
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
  final VoidCallback? onTap;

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

    return Semantics(
      button: onTap != null,
      label:
          '${recommendation.displayTitle}, ${recommendation.recommendationCode}, $statusLabel',
      child: Material(
        color: palette.surface,
        shape: RoundedRectangleBorder(
          borderRadius: AppRadius.mediumAll,
          side: BorderSide(color: palette.border),
        ),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.symmetric(
              horizontal: AppSpacing.s12,
              vertical: AppSpacing.s16,
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Column(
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
                    const SizedBox(height: AppSpacing.s4),
                    Wrap(
                      spacing: AppSpacing.s8,
                      runSpacing: AppSpacing.s4,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: [
                        Text(
                          recommendation.recommendationCode,
                          style: theme.textTheme.labelSmall?.copyWith(
                            color: palette.textSecondary,
                            fontWeight: FontWeight.w600,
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
                  ],
                ),
                Wrap(
                  spacing: AppSpacing.s16,
                  runSpacing: AppSpacing.s4,
                  children: [
                    _MiniMetric(
                      label: 'Legs',
                      value: '${recommendation.resolvedLegCount}',
                    ),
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
