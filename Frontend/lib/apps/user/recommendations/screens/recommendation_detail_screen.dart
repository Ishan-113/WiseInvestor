import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../models/recommendation_models.dart';

/// Detailed view of a WiseInvestor research/admin-maintained recommendation.
class RecommendationDetailScreen extends StatelessWidget {
  const RecommendationDetailScreen({
    super.key,
    required this.recommendation,
    this.onLoadIntoTrade,
  });

  final WiseRecommendation recommendation;
  final ValueChanged<WiseRecommendation>? onLoadIntoTrade;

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

    final entryZone =
        recommendation.entryZoneMin != null &&
            recommendation.entryZoneMax != null
        ? '${InrFormatter.format(recommendation.entryZoneMin!)} – ${InrFormatter.format(recommendation.entryZoneMax!)}'
        : 'Per-leg ranges below';

    return Scaffold(
      appBar: AppBar(
        title: Text(recommendation.recommendationCode),
        actions: const <Widget>[
          Padding(
            padding: EdgeInsets.only(right: AppSpacing.s12),
            child: AppStatusBadge(
              label: 'Demo Research',
              variant: AppStatusVariant.info,
            ),
          ),
        ],
      ),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(AppSpacing.s16),
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 960),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                const AppFeedbackBanner(
                  title: 'DEMO RESEARCH SAMPLE — NOT LIVE ADVISORY',
                  message: 'This recommendation is a deterministic frontend sample illustrating how WiseInvestor research ideas will be displayed once connected to the Backend.',
                  variant: AppFeedbackVariant.info,
                ),
                const SizedBox(height: AppSpacing.s16),
                AppCard(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Wrap(
                        spacing: AppSpacing.s8,
                        runSpacing: AppSpacing.s8,
                        children: [
                          AppStatusBadge(
                            label: recommendation.status.label,
                            variant: _statusVariant(recommendation.status),
                          ),
                          AppStatusBadge(
                            label: recommendation.strategyType.label,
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
                            label: recommendation.validity.label,
                            variant: AppStatusVariant.neutral,
                          ),
                          AppStatusBadge(
                            label: recommendation.riskLevel.label,
                            variant:
                                recommendation.riskLevel ==
                                    RecommendationRiskLevel.high
                                ? AppStatusVariant.warning
                                : AppStatusVariant.neutral,
                          ),
                        ],
                      ),
                      const SizedBox(height: AppSpacing.s12),
                      Text(
                        recommendation.title,
                        style: theme.textTheme.headlineSmall?.copyWith(
                          color: palette.textPrimary,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                      const SizedBox(height: AppSpacing.s4),
                      Text(
                        '${recommendation.underlyingSymbol} • ${recommendation.exchangeCode}'
                        '${recommendation.expiryDate != null ? ' • Expiry: ${recommendation.expiryDate}' : ''}'
                        ' • Published ${InrFormatter.formatDate(recommendation.publishedAt)}',
                        style: theme.textTheme.bodySmall?.copyWith(
                          color: palette.textSecondary,
                        ),
                      ),
                      const SizedBox(height: AppSpacing.s12),
                      Text(
                        recommendation.description,
                        style: theme.textTheme.bodyMedium?.copyWith(
                          color: palette.textPrimary,
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: AppSpacing.s16),
                AppCard(
                  header: const AppSectionHeader(
                    title: 'Key Parameters (Demo)',
                    subtitle: 'Modeled levels and risk metadata',
                  ),
                  child: Column(
                    children: [
                      AppInfoRow(label: 'Entry Zone', value: entryZone),
                      const AppDivider(),
                      if (recommendation.targetValue != null) ...[
                        AppInfoRow(
                          label: 'Target',
                          value: InrFormatter.format(
                            recommendation.targetValue!,
                          ),
                        ),
                        const AppDivider(),
                      ],
                      if (recommendation.stopLossValue != null) ...[
                        AppInfoRow(
                          label: 'Stop-Loss',
                          value: InrFormatter.format(
                            recommendation.stopLossValue!,
                          ),
                        ),
                        const AppDivider(),
                      ],
                      if (recommendation.estimatedCapital != null) ...[
                        AppInfoRow(
                          label: 'Estimated Capital',
                          value: InrFormatter.format(
                            recommendation.estimatedCapital!,
                          ),
                        ),
                        const AppDivider(),
                      ],
                      AppInfoRow(
                        label: 'Timeframe / Validity',
                        value: recommendation.validity.label,
                      ),
                      const AppDivider(),
                      AppInfoRow(
                        label: 'Risk Profile',
                        value: recommendation.riskLevel.label,
                      ),
                      if (recommendation.closedAt != null) ...[
                        const AppDivider(),
                        AppInfoRow(
                          label: 'Closed / Archived On',
                          value: InrFormatter.formatDate(
                            recommendation.closedAt!,
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
                const SizedBox(height: AppSpacing.s16),
                AppCard(
                  header: const AppSectionHeader(
                    title: 'Research Rationale & Risk Notes',
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        recommendation.rationale,
                        style: theme.textTheme.bodyMedium?.copyWith(
                          color: palette.textPrimary,
                        ),
                      ),
                      if (recommendation.riskNotes != null &&
                          recommendation.riskNotes!.isNotEmpty) ...[
                        const SizedBox(height: AppSpacing.s12),
                        Container(
                          width: double.infinity,
                          padding: const EdgeInsets.all(AppSpacing.s12),
                          decoration: BoxDecoration(
                            color: palette.surfaceSubtle,
                            borderRadius: AppRadius.mediumAll,
                            border: Border.all(color: palette.border),
                          ),
                          child: Text(
                            'Risk note: ${recommendation.riskNotes!}',
                            style: theme.textTheme.bodySmall?.copyWith(
                              color: palette.textSecondary,
                            ),
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
                if (recommendation.legs.isNotEmpty) ...[
                  const SizedBox(height: AppSpacing.s16),
                  AppCard(
                    header: AppSectionHeader(
                      title: 'Recommended Legs (${recommendation.legs.length})',
                      subtitle: 'Backend-aligned strategy leg breakdown',
                    ),
                    child: ListView.separated(
                      shrinkWrap: true,
                      physics: const NeverScrollableScrollPhysics(),
                      itemCount: recommendation.legs.length,
                      separatorBuilder: (_, _) => const AppDivider(),
                      itemBuilder: (context, index) {
                        final leg = recommendation.legs[index];
                        return Padding(
                          padding: const EdgeInsets.symmetric(
                            vertical: AppSpacing.s12,
                          ),
                          child: Row(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              AppStatusBadge(
                                label: leg.transactionType,
                                variant: leg.transactionType == 'BUY'
                                    ? AppStatusVariant.success
                                    : AppStatusVariant.danger,
                              ),
                              const SizedBox(width: AppSpacing.s12),
                              Expanded(
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Text(
                                      'Leg #${leg.legNumber}: ${leg.tradingSymbol}',
                                      style: theme.textTheme.bodyMedium
                                          ?.copyWith(
                                            color: palette.textPrimary,
                                            fontWeight: FontWeight.w600,
                                          ),
                                    ),
                                    const SizedBox(height: 2),
                                    Text(
                                      '${leg.exchangeCode} • ${leg.productType} • Qty ${leg.recommendedQuantity} ${leg.quantityType.toLowerCase()} (Lot ${leg.lotSize})',
                                      style: theme.textTheme.bodySmall
                                          ?.copyWith(
                                            color: palette.textSecondary,
                                          ),
                                    ),
                                    if (leg.entryPriceMin != null &&
                                        leg.entryPriceMax != null) ...[
                                      const SizedBox(height: 2),
                                      Text(
                                        'Entry: ${InrFormatter.format(leg.entryPriceMin!)} - ${InrFormatter.format(leg.entryPriceMax!)}',
                                        style: AppTypography.financialNumber(
                                          fontSize: 12,
                                          fontWeight: FontWeight.w500,
                                          color: palette.textSecondary,
                                        ),
                                      ),
                                    ],
                                  ],
                                ),
                              ),
                              AppStatusBadge(
                                label: leg.legStatus,
                                variant: AppStatusVariant.neutral,
                              ),
                            ],
                          ),
                        );
                      },
                    ),
                  ),
                ],
                if (!recommendation.status.isActionable) ...[
                  const SizedBox(height: AppSpacing.s16),
                  AppFeedbackBanner(
                    title:
                        'Historical / Non-Actionable Status (${recommendation.status.label})',
                    message:
                        'This demonstration research sample is marked ${recommendation.status.label.toLowerCase()} and cannot be loaded as a new Trade draft.',
                    variant: AppFeedbackVariant.info,
                  ),
                ] else if (onLoadIntoTrade != null) ...[
                  const SizedBox(height: AppSpacing.s24),
                  AppButton(
                    text: recommendation.isMultiLegStrategy
                        ? 'Load Strategy Draft in Trade (Demo)'
                        : 'Draft Simulated Order in Trade (Demo)',
                    isFullWidth: true,
                    icon: const Icon(Icons.candlestick_chart_outlined),
                    onPressed: () {
                      Navigator.of(context).pop();
                      onLoadIntoTrade!(recommendation);
                    },
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }
}
