import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../navigation/user_routes.dart';

/// Help & Support informational card for the Account workspace.
class HelpSupportSection extends StatelessWidget {
  const HelpSupportSection({super.key});

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    return AppCard(
      header: const AppSectionHeader(
        title: 'Help & Support',
        subtitle: 'Guidance on WiseInvestor research recommendations & broker execution',
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const AppInfoRow(
            label: 'Platform Model',
            value: 'Researcher-published recommendations • User-confirmed execution',
          ),
          const AppDivider(),
          const AppInfoRow(
            label: 'Broker Linking',
            value: 'Explore the dashboard first, then connect a supported broker in Connected Brokers. Broker capabilities vary; verified connection is required for first-time paid strategy setup.',
          ),
          const AppDivider(),
          const AppInfoRow(
            label: 'Order Safety',
            value: 'Accepting never places an order until Final Confirmation',
          ),
          const SizedBox(height: AppSpacing.s12),
          Text(
            'If an execution fails or shows partial fills, open My Trades and use Reconcile Status to verify the exact order book state with your broker before retrying.',
            style: theme.textTheme.bodySmall?.copyWith(
              color: palette.textSecondary,
            ),
          ),
          const SizedBox(height: AppSpacing.s12),
          Wrap(
            spacing: AppSpacing.s8,
            runSpacing: AppSpacing.s8,
            children: [
              AppButton(
                text: 'Information Hub',
                variant: AppButtonVariant.outlined,
                icon: const Icon(Icons.info_outline_rounded),
                onPressed: () =>
                    Navigator.of(context).pushNamed(UserRoutes.informationHub),
              ),
              AppButton(
                text: 'FAQs',
                variant: AppButtonVariant.text,
                icon: const Icon(Icons.quiz_outlined),
                onPressed: () =>
                    Navigator.of(context).pushNamed(UserRoutes.informationFaqs),
              ),
            ],
          ),
        ],
      ),
    );
  }
}
