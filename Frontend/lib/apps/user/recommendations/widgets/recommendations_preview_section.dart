import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../models/recommendation_models.dart';

enum _PreviewFilter {
  all('All'),
  active('Active'),
  multiLeg('Multi-Leg'),
  equity('Equity');

  const _PreviewFilter(this.label);

  final String label;
}

/// Dashboard preview card for WiseInvestor Admin/Research-maintained
/// demonstration recommendations.
class RecommendationsPreviewSection extends StatefulWidget {
  const RecommendationsPreviewSection({
    super.key,
    required this.recommendations,
    required this.onSelectRecommendation,
    this.onViewAll,
    this.maxItems = 3,
  });

  final List<WiseRecommendation> recommendations;
  final ValueChanged<WiseRecommendation> onSelectRecommendation;
  final VoidCallback? onViewAll;
  final int maxItems;

  @override
  State<RecommendationsPreviewSection> createState() =>
      _RecommendationsPreviewSectionState();
}

class _RecommendationsPreviewSectionState
    extends State<RecommendationsPreviewSection> {
  _PreviewFilter _filter = _PreviewFilter.all;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final filtered = widget.recommendations
        .where((rec) {
          return switch (_filter) {
            _PreviewFilter.all => true,
            _PreviewFilter.active => rec.status.isActionable,
            _PreviewFilter.multiLeg => rec.isMultiLegStrategy,
            _PreviewFilter.equity =>
              rec.category == RecommendationCategory.equity,
          };
        })
        .take(widget.maxItems)
        .toList(growable: false);

    return AppCard(
      header: AppSectionHeader(
        title: 'WiseInvestor Research Ideas',
        subtitle: 'Admin-curated strategy & equity ideas (Demo Sample — not live advisory)',
        trailing: Wrap(
          spacing: AppSpacing.s8,
          runSpacing: AppSpacing.s4,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            const AppStatusBadge(
              label: 'Demo Research',
              variant: AppStatusVariant.info,
              semanticsLabel: 'Demonstration research recommendations',
            ),
            if (widget.onViewAll != null)
              AppButton(
                text: 'View all',
                variant: AppButtonVariant.text,
                size: AppButtonSize.small,
                onPressed: widget.onViewAll,
              ),
          ],
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          Wrap(
            spacing: AppSpacing.s8,
            runSpacing: AppSpacing.s8,
            children: [
              for (final f in _PreviewFilter.values)
                _ChoiceChip(
                  label: f.label,
                  selected: _filter == f,
                  onTap: () => setState(() => _filter = f),
                ),
            ],
          ),
          const SizedBox(height: AppSpacing.s12),
          if (filtered.isEmpty)
            const AppEmptyState(
              title: 'No Matching Ideas',
              description:
                  'No demonstration recommendations match the selected filter.',
              padding: EdgeInsets.symmetric(vertical: AppSpacing.s24),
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
                return _RecommendationPreviewTile(
                  recommendation: rec,
                  palette: palette,
                  onTap: () => widget.onSelectRecommendation(rec),
                );
              },
            ),
        ],
      ),
    );
  }
}

class _RecommendationPreviewTile extends StatelessWidget {
  const _RecommendationPreviewTile({
    required this.recommendation,
    required this.palette,
    required this.onTap,
  });

  final WiseRecommendation recommendation;
  final AppColorPalette palette;
  final VoidCallback onTap;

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

  AppStatusVariant _directionVariant(RecommendationStrategyType type) {
    return switch (type) {
      RecommendationStrategyType.bullish => AppStatusVariant.success,
      RecommendationStrategyType.bearish => AppStatusVariant.danger,
      RecommendationStrategyType.neutral ||
      RecommendationStrategyType.custom => AppStatusVariant.neutral,
    };
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final entryText =
        recommendation.entryZoneMin != null &&
            recommendation.entryZoneMax != null
        ? '${InrFormatter.format(recommendation.entryZoneMin!)} - ${InrFormatter.format(recommendation.entryZoneMax!)}'
        : 'See leg details';

    return Semantics(
      button: true,
      label:
          '${recommendation.title}, ${recommendation.underlyingSymbol}, status ${recommendation.status.label}, demo recommendation',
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
                      label: recommendation.status.label,
                      variant: _statusVariant(recommendation.status),
                    ),
                    AppStatusBadge(
                      label: recommendation.strategyType.label,
                      variant: _directionVariant(recommendation.strategyType),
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
                const SizedBox(height: AppSpacing.s4),
                Text(
                  recommendation.description,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: palette.textSecondary,
                  ),
                ),
                const SizedBox(height: AppSpacing.s8),
                Wrap(
                  spacing: AppSpacing.s16,
                  runSpacing: AppSpacing.s4,
                  children: [
                    _MiniMetric(label: 'Entry Zone', value: entryText),
                    if (recommendation.targetValue != null)
                      _MiniMetric(
                        label: 'Target',
                        value: InrFormatter.format(recommendation.targetValue!),
                      ),
                    if (recommendation.stopLossValue != null)
                      _MiniMetric(
                        label: 'Stop-Loss',
                        value: InrFormatter.format(
                          recommendation.stopLossValue!,
                        ),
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

class _ChoiceChip extends StatelessWidget {
  const _ChoiceChip({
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
      label: 'Filter recommendations by $label',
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
