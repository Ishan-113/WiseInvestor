import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../data/suggestion_decision_repository.dart';
import '../models/recommendation_models.dart';

/// Displays researcher-published suggestions linked to a specific instrument.
class RelatedRecommendationsCard extends StatelessWidget {
  const RelatedRecommendationsCard({
    super.key,
    required this.title,
    required this.subtitle,
    required this.recommendations,
    required this.onSelectRecommendation,
    this.decisionRepository,
    this.clock,
    this.isDemo = false,
    this.emptyMessage =
        'No researcher recommendations are linked to this instrument yet.',
  });

  final String title;
  final String subtitle;
  final List<WiseRecommendation> recommendations;
  final ValueChanged<WiseRecommendation> onSelectRecommendation;
  final SuggestionDecisionRepository? decisionRepository;
  final DateTime Function()? clock;
  final bool isDemo;
  final String emptyMessage;

  AppStatusVariant _statusVariant(
    WiseRecommendation rec,
    SuggestionEffectiveState? effectiveState,
  ) {
    if (effectiveState != null) {
      return switch (effectiveState) {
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
    return switch (rec.status) {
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
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;
    final now = (clock ?? DateTime.now)();
    final showDemoBadge =
        isDemo || recommendations.any((r) => r.isSimulatedDemo);

    return AppCard(
      header: AppSectionHeader(
        title: title,
        subtitle: subtitle,
        trailing: AppStatusBadge(
          label: showDemoBadge ? 'Sample ideas' : 'Recommendations',
          variant: AppStatusVariant.info,
        ),
      ),
      child: recommendations.isEmpty
          ? AppEmptyState(
              icon: const Icon(Icons.analytics_outlined),
              title: 'No Linked Recommendations',
              description: emptyMessage,
              padding: const EdgeInsets.symmetric(vertical: AppSpacing.s16),
            )
          : ListView.separated(
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              itemCount: recommendations.length,
              separatorBuilder: (_, _) => const AppDivider(),
              itemBuilder: (context, index) {
                final rec = recommendations[index];
                final effectiveState = decisionRepository?.resolveState(
                  rec,
                  now,
                );
                final label = effectiveState?.label ?? rec.status.label;
                return InkWell(
                  onTap: () => onSelectRecommendation(rec),
                  borderRadius: AppRadius.smallAll,
                  child: Padding(
                    padding: const EdgeInsets.symmetric(
                      vertical: AppSpacing.s12,
                    ),
                    child: Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                rec.displayTitle,
                                style: theme.textTheme.bodyMedium?.copyWith(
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
                                    '${rec.underlyingSymbol} • ${rec.recommendationCode}',
                                    style: theme.textTheme.labelSmall
                                        ?.copyWith(
                                          color: palette.textSecondary,
                                          fontWeight: FontWeight.w600,
                                        ),
                                  ),
                                  AppStatusBadge(
                                    label: label,
                                    variant: _statusVariant(
                                      rec,
                                      effectiveState,
                                    ),
                                  ),
                                  AppStatusBadge(
                                    label: rec.directionSummary,
                                    variant: AppStatusVariant.neutral,
                                  ),
                                ],
                              ),
                              const SizedBox(height: 2),
                              Text(
                                '${rec.validity.label} • ${rec.riskLevel.label} • ${rec.resolvedLegCount} leg(s)',
                                style: theme.textTheme.bodySmall?.copyWith(
                                  color: palette.textSecondary,
                                ),
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(width: AppSpacing.s8),
                        Icon(
                          Icons.chevron_right_rounded,
                          color: palette.textSecondary,
                        ),
                      ],
                    ),
                  ),
                );
              },
            ),
    );
  }
}
