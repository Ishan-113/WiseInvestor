import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';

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
        subtitle:
            'Guidance on WiseInvestor research suggestions & broker execution',
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const AppInfoRow(
            label: 'Platform Model',
            value:
                'Researcher-published suggestions • User-confirmed execution',
          ),
          const AppDivider(),
          const AppInfoRow(
            label: 'Broker Linking',
            value: 'Optional — connect or reconnect Zerodha Kite in Connected Brokers',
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
        ],
      ),
    );
  }
}
