import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../models/recommendation_models.dart';

/// Displays WiseInvestor research recommendations linked to a specific
/// instrument or multi-leg strategy workspace.
class RelatedRecommendationsCard extends StatelessWidget {
  const RelatedRecommendationsCard({
    super.key,
    required this.title,
    required this.subtitle,
    required this.recommendations,
    required this.onSelectRecommendation,
    this.emptyMessage =
        'No demonstration recommendations are linked to this instrument yet.',
  });

  final String title;
  final String subtitle;
  final List<WiseRecommendation> recommendations;
  final ValueChanged<WiseRecommendation> onSelectRecommendation;
  final String emptyMessage;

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

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    return AppCard(
      header: AppSectionHeader(
        title: title,
        subtitle: subtitle,
        trailing: const AppStatusBadge(
          label: 'Demo Research',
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
                              Wrap(
                                spacing: AppSpacing.s8,
                                runSpacing: AppSpacing.s4,
                                children: [
                                  Text(
                                    rec.recommendationCode,
                                    style: theme.textTheme.labelMedium
                                        ?.copyWith(
                                          color: palette.interactiveLink,
                                          fontWeight: FontWeight.w700,
                                        ),
                                  ),
                                  AppStatusBadge(
                                    label: rec.status.label,
                                    variant: _statusVariant(rec.status),
                                  ),
                                  AppStatusBadge(
                                    label: rec.strategyType.label,
                                    variant: AppStatusVariant.neutral,
                                  ),
                                ],
                              ),
                              const SizedBox(height: AppSpacing.s4),
                              Text(
                                rec.title,
                                style: theme.textTheme.bodyMedium?.copyWith(
                                  color: palette.textPrimary,
                                  fontWeight: FontWeight.w600,
                                ),
                              ),
                              const SizedBox(height: 2),
                              Text(
                                '${rec.validity.label} • ${rec.riskLevel.label} • ${rec.legs.length} leg(s)',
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
