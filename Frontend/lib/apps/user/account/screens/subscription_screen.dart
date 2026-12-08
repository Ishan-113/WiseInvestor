import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';

/// Dedicated placeholder screen for upcoming Subscription management and
/// Payment Gateway integration.
///
/// Explicitly avoids inventing plans, pricing, billing periods, benefits,
/// limits, payment providers, or functional checkout controls.
class SubscriptionScreen extends StatelessWidget {
  const SubscriptionScreen({super.key, this.embedded = false});

  final bool embedded;

  static const List<String> _paymentGatewayRoadmap = <String>[
    'Payment gateway integration',
    'Secure payment processing',
    'Payment success and failure handling',
    'Transaction history and receipts',
    'Subscription payment verification',
    'Payment status synchronization with the backend',
  ];

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    return Scaffold(
      appBar: embedded ? null : AppBar(title: const Text('Subscription')),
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
                constraints: const BoxConstraints(maxWidth: 1000),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    const AppFeedbackBanner(
                      title: 'Subscription Management — Coming Soon',
                      message: 'Subscription management is planned for a future WiseInvestor release. No plans, pricing, billing cycles, or payment flows are active yet.',
                      variant: AppFeedbackVariant.info,
                    ),
                    const SizedBox(height: AppSpacing.s24),
                    AppCard(
                      header: const AppSectionHeader(
                        title: 'Subscription',
                        subtitle: 'Planned membership status, plan details, and billing history',
                        trailing: AppStatusBadge(
                          label: 'Coming Soon',
                          variant: AppStatusVariant.warning,
                          semanticsLabel: 'Subscription status: Coming Soon',
                        ),
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          const AppInfoRow(
                            label: 'Current Subscription Status',
                            value: 'Not Yet Available',
                            description: 'No active subscription is associated with your account.',
                          ),
                          const AppDivider(),
                          const AppInfoRow(
                            label: 'Plan Details',
                            value: 'Not Yet Available',
                            description: 'Subscription plans and terms have not been published yet.',
                          ),
                          const AppDivider(),
                          const AppInfoRow(
                            label: 'Subscription History',
                            value: 'Not Yet Available',
                            description: 'Billing records will appear here once subscription management launches.',
                          ),
                          const AppDivider(),
                          const AppInfoRow(
                            label: 'Renewal & Cancellation',
                            value: 'Not Yet Available',
                            description: 'Renewal dates and cancellation controls will become available after backend billing integration.',
                          ),
                          const SizedBox(height: AppSpacing.s16),
                          Container(
                            padding: const EdgeInsets.all(AppSpacing.s12),
                            decoration: BoxDecoration(
                              color: palette.surfaceSubtle,
                              borderRadius: AppRadius.mediumAll,
                              border: Border.all(color: palette.border),
                            ),
                            child: Row(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Icon(
                                  Icons.info_outline_rounded,
                                  size: 18,
                                  color: palette.textSecondary,
                                ),
                                const SizedBox(width: AppSpacing.s8),
                                Expanded(
                                  child: Text(
                                    'This section is a non-functional placeholder. No paid subscription or billing commitment is active.',
                                    style: theme.textTheme.bodySmall?.copyWith(
                                      color: palette.textSecondary,
                                    ),
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(height: AppSpacing.s24),
                    AppCard(
                      header: const AppSectionHeader(
                        title: 'Payment Gateway',
                        subtitle: 'Planned payment capabilities reserved for future backend release',
                        trailing: AppStatusBadge(
                          label: 'Pending Implementation',
                          variant: AppStatusVariant.neutral,
                          semanticsLabel:
                              'Payment Gateway status: Pending Implementation',
                        ),
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          const AppFeedbackBanner(
                            title: 'No Active Payment Processing',
                            message: 'No payment gateway is integrated yet, and no payment details are collected or stored by WiseInvestor.',
                            variant: AppFeedbackVariant.info,
                          ),
                          const SizedBox(height: AppSpacing.s16),
                          Text(
                            'Planned Capabilities',
                            style: theme.textTheme.titleSmall?.copyWith(
                              color: palette.textPrimary,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                          const SizedBox(height: AppSpacing.s8),
                          for (
                            var i = 0;
                            i < _paymentGatewayRoadmap.length;
                            i++
                          ) ...[
                            if (i > 0) const AppDivider(height: AppSpacing.s8),
                            _PlannedCapabilityRow(
                              label: _paymentGatewayRoadmap[i],
                              palette: palette,
                            ),
                          ],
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

class _PlannedCapabilityRow extends StatelessWidget {
  const _PlannedCapabilityRow({required this.label, required this.palette});

  final String label;
  final AppColorPalette palette;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);

    return Padding(
      padding: const EdgeInsets.symmetric(vertical: AppSpacing.s8),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.center,
        children: [
          Icon(Icons.schedule_outlined, size: 18, color: palette.textSecondary),
          const SizedBox(width: AppSpacing.s12),
          Expanded(
            child: Text(
              label,
              style: theme.textTheme.bodyMedium?.copyWith(
                color: palette.textPrimary,
              ),
            ),
          ),
          const SizedBox(width: AppSpacing.s8),
          const AppStatusBadge(
            label: 'Planned',
            variant: AppStatusVariant.neutral,
          ),
        ],
      ),
    );
  }
}
