import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../trading/models/trading_models.dart';
import '../utils/inr_formatter.dart';

/// Dashboard section displaying active (Pending, Submitted, Partially Executed)
/// executions with an entry point to `My Trades`.
class ActiveExecutionsSection extends StatelessWidget {
  const ActiveExecutionsSection({
    super.key,
    required this.executions,
    this.onViewMyTrades,
  });

  final List<SimulatedStrategyExecution> executions;
  final VoidCallback? onViewMyTrades;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final active = executions
        .where(
          (e) =>
              e.status == StrategyExecutionStatus.pending ||
              e.status == StrategyExecutionStatus.submitted ||
              e.status == StrategyExecutionStatus.partiallyExecuted,
        )
        .take(4)
        .toList(growable: false);

    return AppCard(
      header: AppSectionHeader(
        title: 'Active Executions',
        subtitle: 'Live submitted and partially filled recommendation executions',
        trailing: onViewMyTrades == null
            ? null
            : AppButton(
                text: 'My Trades',
                variant: AppButtonVariant.text,
                size: AppButtonSize.small,
                onPressed: onViewMyTrades,
              ),
      ),
      child: active.isEmpty
          ? const AppEmptyState(
              icon: Icon(Icons.playlist_play_rounded),
              title: 'No Active Executions',
              description: 'Pending, submitted, or partially filled recommendation executions will appear here.',
              padding: EdgeInsets.symmetric(vertical: AppSpacing.s16),
            )
          : ListView.separated(
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              itemCount: active.length,
              separatorBuilder: (_, _) => const AppDivider(),
              itemBuilder: (context, index) {
                final exec = active[index];
                final filledLegs = exec.legs
                    .where((l) => l.status == StrategyLegStatus.filled)
                    .length;
                return Padding(
                  padding: const EdgeInsets.symmetric(vertical: AppSpacing.s8),
                  child: Row(
                    children: [
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Wrap(
                              spacing: AppSpacing.s8,
                              runSpacing: AppSpacing.s4,
                              crossAxisAlignment: WrapCrossAlignment.center,
                              children: [
                                Text(
                                  exec.strategyName,
                                  style: theme.textTheme.bodyMedium?.copyWith(
                                    color: palette.textPrimary,
                                    fontWeight: FontWeight.w600,
                                  ),
                                ),
                                AppStatusBadge(
                                  label: exec.status.label,
                                  variant:
                                      exec.status ==
                                          StrategyExecutionStatus
                                              .partiallyExecuted
                                      ? AppStatusVariant.warning
                                      : AppStatusVariant.info,
                                ),
                              ],
                            ),
                            const SizedBox(height: 2),
                            Text(
                              '${exec.recommendationCode ?? exec.executionCode} • $filledLegs/${exec.legs.length} legs filled • ${InrFormatter.formatTimestamp(exec.initiatedAt)}',
                              style: theme.textTheme.bodySmall?.copyWith(
                                color: palette.textSecondary,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                );
              },
            ),
    );
  }
}
