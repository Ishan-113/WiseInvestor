import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../screens/subscription_screen.dart';

/// Account and Dashboard entry card for subscription selection.
class SubscriptionEntrySection extends StatelessWidget {
  const SubscriptionEntrySection({
    super.key,
    this.compact = false,
    this.selectedTier,
    this.onOpenSubscription,
  });

  /// Renders a restrained single-card summary suitable for the Dashboard when
  /// true; renders the Account workspace section when false.
  final bool compact;
  final String? selectedTier;

  /// Optional override for opening [SubscriptionScreen]. Defaults to pushing
  /// [SubscriptionScreen] via [Navigator].
  final VoidCallback? onOpenSubscription;

  void _openSubscription(BuildContext context) {
    if (onOpenSubscription != null) {
      onOpenSubscription!();
      return;
    }
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => SubscriptionScreen(selectedTier: selectedTier),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    if (compact) {
      return AppCard(
        padding: const EdgeInsets.all(AppSpacing.s16),
        child: LayoutBuilder(
          builder: (context, constraints) {
            final isNarrow = constraints.maxWidth < 520;
            final summary = Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Container(
                  width: 36,
                  height: 36,
                  decoration: BoxDecoration(
                    color: palette.surfaceSubtle,
                    borderRadius: AppRadius.mediumAll,
                    border: Border.all(color: palette.border),
                  ),
                  child: Icon(
                    Icons.workspace_premium_outlined,
                    size: 18,
                    color: palette.interactiveLink,
                  ),
                ),
                const SizedBox(width: AppSpacing.s12),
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
                            'Subscription',
                            style: theme.textTheme.titleSmall?.copyWith(
                              color: palette.textPrimary,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                          AppStatusBadge(
                            label: selectedTier == null
                                ? 'Coming Soon'
                                : 'Plan selected',
                            variant: AppStatusVariant.warning,
                          ),
                        ],
                      ),
                      const SizedBox(height: AppSpacing.s4),
                      Text(
                        selectedTier == null
                            ? 'Subscription management is planned (Not Yet Available).'
                            : 'View your plan and local demo checkout options.',
                        style: theme.textTheme.bodySmall?.copyWith(
                          color: palette.textSecondary,
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            );

            final actionButton = AppButton(
              text: 'View Subscription',
              semanticsLabel: 'Open Subscription page',
              variant: AppButtonVariant.outlined,
              size: AppButtonSize.small,
              onPressed: () => _openSubscription(context),
            );

            if (isNarrow) {
              return Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  summary,
                  const SizedBox(height: AppSpacing.s12),
                  actionButton,
                ],
              );
            }

            return Row(
              crossAxisAlignment: CrossAxisAlignment.center,
              children: [
                Expanded(child: summary),
                const SizedBox(width: AppSpacing.s16),
                actionButton,
              ],
            );
          },
        ),
      );
    }

    return AppCard(
      header: AppSectionHeader(
        title: 'Subscription',
        subtitle: selectedTier == null
            ? 'Planned membership management and payment integration'
            : 'Current plan and available upgrades',
        trailing: AppStatusBadge(
          label: selectedTier == null ? 'Coming Soon' : 'Plan selected',
          variant: AppStatusVariant.warning,
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          AppInfoRow(
            label: 'Current Subscription',
            value:
                SubscriptionScreen.tierLabel(selectedTier) ??
                'Not Yet Available',
          ),
          const AppDivider(),
          AppInfoRow(
            label: 'Payment Gateway',
            value: selectedTier == null
                ? 'Pending Implementation'
                : 'Local demo only; real billing pending',
          ),
          const SizedBox(height: AppSpacing.s12),
          Text(
            selectedTier == null
                ? 'Subscription plans, billing history, and payment integration are planned for a future release.'
                : 'You can upgrade via simulated checkout. No real payment is collected.',
            style: theme.textTheme.bodySmall?.copyWith(
              color: palette.textSecondary,
            ),
          ),
          const SizedBox(height: AppSpacing.s16),
          Align(
            alignment: Alignment.centerLeft,
            child: AppButton(
              text: 'View Subscription',
              semanticsLabel: 'Open Subscription page',
              variant: AppButtonVariant.outlined,
              size: AppButtonSize.small,
              icon: const Icon(Icons.workspace_premium_outlined),
              onPressed: () => _openSubscription(context),
            ),
          ),
        ],
      ),
    );
  }
}
