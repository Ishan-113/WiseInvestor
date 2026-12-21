import 'package:material_ui/material_ui.dart';

import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../models/user_dashboard_models.dart';
import '../utils/inr_formatter.dart';

/// A high-contrast portfolio statement with a silver highlight and separate KPIs.
class PortfolioOverviewSection extends StatelessWidget {
  const PortfolioOverviewSection({
    super.key,
    required this.summary,
    this.onOpenBrokerPortfolio,
  });

  final PortfolioSummary summary;
  final VoidCallback? onOpenBrokerPortfolio;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;
    final hasData = summary.hasData;
    final value = hasData ? InrFormatter.format(summary.currentValue) : '—';
    final invested = hasData
        ? 'Invested ${InrFormatter.format(summary.totalInvested)}'
              '${summary.totalHoldingsCount > 0 ? ' · ${summary.totalHoldingsCount} holdings' : ''}'
        : 'Awaiting broker sync';

    Color pnlColor(bool positive) => isDark
        ? (positive ? const Color(0xFF86EFAC) : const Color(0xFFFCA5A5))
        : (positive ? const Color(0xFF166534) : const Color(0xFFB42318));

    final metrics = [
      _StatementMetric(
        label: "Today's P&L",
        value: hasData && summary.hasDayChange
            ? InrFormatter.format(summary.dayChangeAmount, signed: true)
            : '—',
        supportingValue: hasData && summary.hasDayChange
            ? InrFormatter.formatPercent(summary.dayChangePercent)
            : null,
        color: hasData && summary.hasDayChange
            ? pnlColor(summary.isDayPositive)
            : palette.textSecondary,
      ),
      _StatementMetric(
        label: 'Overall P&L',
        value: hasData
            ? InrFormatter.format(summary.profitLoss, signed: true)
            : '—',
        supportingValue: hasData
            ? 'Return ${InrFormatter.formatPercent(summary.returnPercent)}'
            : null,
        color: hasData ? pnlColor(summary.isProfit) : palette.textSecondary,
      ),
      _StatementMetric(
        label: 'Available Funds',
        value: summary.availableFunds == null
            ? '—'
            : InrFormatter.format(summary.availableFunds!),
        color: palette.textPrimary,
      ),
    ];

    return DecoratedBox(
      decoration: BoxDecoration(
        borderRadius: AppRadius.largeAll,
        border: Border.all(color: palette.borderStrong),
        boxShadow: [
          BoxShadow(
            color: AppColors.deepGraphite.withValues(
              alpha: isDark ? 0.22 : 0.08,
            ),
            offset: const Offset(0, 6),
            blurRadius: 20,
          ),
        ],
      ),
      child: ClipRRect(
        borderRadius: AppRadius.largeAll,
        child: LayoutBuilder(
          builder: (context, constraints) {
            final wide = constraints.maxWidth >= 760;
            final balance = DecoratedBox(
              key: const ValueKey('portfolio-balance-band'),
              decoration: const BoxDecoration(
                gradient: LinearGradient(
                  begin: Alignment.topLeft,
                  end: Alignment.bottomRight,
                  stops: [0, 0.44, 1],
                  colors: [
                    Color(0xFF454F4D),
                    Color(0xFF293936),
                    Color(0xFF182823),
                  ],
                ),
              ),
              child: Padding(
                padding: EdgeInsets.symmetric(
                  horizontal: wide ? AppSpacing.s24 : AppSpacing.s16,
                  vertical: AppSpacing.s16,
                ),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Row(
                      children: [
                        Expanded(
                          child: Text(
                            'Portfolio Overview',
                            style: theme.textTheme.titleSmall?.copyWith(
                              color: const Color(0xFFB9EBDE),
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                        ),
                        if (!wide && onOpenBrokerPortfolio != null) ...[
                          const SizedBox(width: AppSpacing.s8),
                          _holdingsLink(theme, const Color(0xFFB9EBDE)),
                        ],
                      ],
                    ),
                    const SizedBox(height: AppSpacing.s8),
                    Text(
                      'CURRENT PORTFOLIO VALUE',
                      style: theme.textTheme.labelSmall?.copyWith(
                        color: const Color(0xFFBDE0D7),
                        fontWeight: FontWeight.w700,
                        letterSpacing: 1.0,
                      ),
                    ),
                    FittedBox(
                      fit: BoxFit.scaleDown,
                      alignment: Alignment.centerLeft,
                      child: Text(
                        value,
                        maxLines: 1,
                        style: AppTypography.financialNumber(
                          fontSize: wide ? 38 : 30,
                          fontWeight: FontWeight.w700,
                          color: Colors.white,
                        ),
                      ),
                    ),
                    const SizedBox(height: AppSpacing.s4),
                    Text(
                      invested,
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      style: theme.textTheme.labelMedium?.copyWith(
                        color: const Color(0xFFCBE3DC),
                      ),
                    ),
                  ],
                ),
              ),
            );

            final rail = DecoratedBox(
              decoration: BoxDecoration(
                color: palette.surface,
                gradient: (MediaQuery.maybeOf(context)?.highContrast ?? false)
                    ? null
                    : AppColors.frostedCardGradient(isDark),
              ),
              child: Padding(
                padding: EdgeInsets.symmetric(
                  horizontal: wide ? AppSpacing.s24 : AppSpacing.s12,
                  vertical: AppSpacing.s12,
                ),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  mainAxisAlignment: MainAxisAlignment.center,
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    if (wide && onOpenBrokerPortfolio != null)
                      Align(
                        alignment: AlignmentDirectional.centerEnd,
                        child: _holdingsLink(theme, palette.interactiveLink),
                      ),
                    Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        for (var i = 0; i < metrics.length; i++) ...[
                          if (i > 0)
                            SizedBox(
                              height: 40,
                              child: VerticalDivider(
                                color: palette.border,
                                width: AppSpacing.s12,
                              ),
                            ),
                          Expanded(child: metrics[i]),
                        ],
                      ],
                    ),
                  ],
                ),
              ),
            );

            if (!wide) {
              return Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [balance, rail],
              );
            }
            return IntrinsicHeight(
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Expanded(flex: 4, child: balance),
                  Expanded(flex: 6, child: rail),
                ],
              ),
            );
          },
        ),
      ),
    );
  }

  Widget _holdingsLink(ThemeData theme, Color color) {
    return TextButton(
      onPressed: onOpenBrokerPortfolio,
      style: TextButton.styleFrom(
        foregroundColor: color,
        visualDensity: VisualDensity.compact,
        minimumSize: const Size(0, 36),
        padding: const EdgeInsets.symmetric(horizontal: AppSpacing.s4),
        textStyle: theme.textTheme.labelMedium?.copyWith(
          fontWeight: FontWeight.w700,
        ),
      ),
      child: const Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Text('Holdings & Funds'),
          SizedBox(width: AppSpacing.s4),
          Icon(Icons.north_east_rounded, size: 13),
        ],
      ),
    );
  }
}

class _StatementMetric extends StatelessWidget {
  const _StatementMetric({
    required this.label,
    required this.value,
    required this.color,
    this.supportingValue,
  });

  final String label;
  final String value;
  final String? supportingValue;
  final Color color;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final palette = theme.brightness == Brightness.dark
        ? AppColors.dark
        : AppColors.light;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(
          label,
          maxLines: 2,
          overflow: TextOverflow.ellipsis,
          style: theme.textTheme.labelSmall?.copyWith(
            color: palette.textSecondary,
            fontWeight: FontWeight.w600,
          ),
        ),
        const SizedBox(height: AppSpacing.s4),
        FittedBox(
          fit: BoxFit.scaleDown,
          alignment: Alignment.centerLeft,
          child: Text(
            value,
            maxLines: 1,
            style: AppTypography.financialNumber(
              fontSize: 17,
              fontWeight: FontWeight.w700,
              color: color,
            ),
          ),
        ),
        if (supportingValue != null) ...[
          const SizedBox(height: AppSpacing.s2),
          Text(
            supportingValue!,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: theme.textTheme.labelSmall?.copyWith(
              color: palette.textSecondary,
            ),
          ),
        ],
      ],
    );
  }
}
