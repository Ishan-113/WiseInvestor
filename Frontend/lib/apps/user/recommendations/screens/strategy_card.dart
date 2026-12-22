import 'package:material_ui/material_ui.dart';

/// Reusable strategy shelf item. Its feed and evidence are independent.
class StrategyCard extends StatelessWidget {
  const StrategyCard({
    super.key,
    required this.title,
    required this.subtitle,
    required this.signals,
    this.backtest,
  });

  final String title, subtitle;
  final Widget signals;
  final StrategyBacktest? backtest;

  @override
  Widget build(BuildContext context) => Card(
    margin: EdgeInsets.zero,
    child: ExpansionTile(
      key: PageStorageKey<String>('strategy:$title'),
      initiallyExpanded: true,
      maintainState: true,
      title: Text(title, style: Theme.of(context).textTheme.titleLarge),
      subtitle: Text(subtitle),
      childrenPadding: const EdgeInsets.fromLTRB(12, 0, 12, 12),
      children: [
        LayoutBuilder(
          builder: (_, box) {
            final evidence =
                backtest ??
                const Text(
                  'No historical backtest published for this strategy.',
                );
            if (box.maxWidth >= 720) {
              return Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(flex: 4, child: signals),
                  const SizedBox(width: 16),
                  Expanded(flex: 6, child: evidence),
                ],
              );
            }
            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [evidence, const SizedBox(height: 12), signals],
            );
          },
        ),
      ],
    ),
  );
}

class StrategyBacktest extends StatelessWidget {
  const StrategyBacktest({
    super.key,
    required this.variant,
    required this.period,
    required this.net,
    required this.winRate,
    required this.trades,
    required this.drawdown,
    required this.details,
    this.chart,
  });

  final String variant, period, net, winRate, trades, drawdown;

  final Widget? chart;
  final Widget details;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final metrics = {
      'Win rate': winRate,
      'Closed trades': trades,
      'Max drawdown': drawdown,
    };
    return DecoratedBox(
      decoration: BoxDecoration(
        border: Border.all(color: theme.colorScheme.outlineVariant),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(12, 10, 12, 4),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('Historical backtest', style: theme.textTheme.titleMedium),
            Text(period, style: theme.textTheme.bodySmall),
            const SizedBox(height: 8),
            Text(
              net,
              style: theme.textTheme.headlineSmall?.copyWith(
                fontWeight: FontWeight.w700,
              ),
            ),
            Text('Net after modeled costs', style: theme.textTheme.bodySmall),
            if (chart != null) ...[const SizedBox(height: 8), chart!],
            const SizedBox(height: 8),
            LayoutBuilder(
              builder: (_, box) {
                final width = box.maxWidth >= 270
                    ? (box.maxWidth - 24) / 3
                    : box.maxWidth >= 182
                    ? (box.maxWidth - 12) / 2
                    : box.maxWidth;
                return Wrap(
                  spacing: 12,
                  runSpacing: 8,
                  children: [
                    for (final metric in metrics.entries)
                      SizedBox(
                        width: width,
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              metric.value,
                              style: theme.textTheme.titleMedium,
                            ),
                            Text(metric.key, style: theme.textTheme.bodySmall),
                          ],
                        ),
                      ),
                  ],
                );
              },
            ),
            const SizedBox(height: 8),
            Text(
              'Historical simulation. Kite did not reproduce this result.',
              style: theme.textTheme.bodySmall,
            ),
            ExpansionTile(
              tilePadding: EdgeInsets.zero,
              expandedCrossAxisAlignment: CrossAxisAlignment.start,
              title: const Text('Test details'),
              children: [
                Text(variant, style: theme.textTheme.titleSmall),
                const SizedBox(height: 10),
                details,
                const SizedBox(height: 8),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

/// Compact breakdown of realized historical trades and their assumptions.
class BacktestBreakdown extends StatelessWidget {
  const BacktestBreakdown({
    super.key,
    required this.wins,
    required this.losses,
    required this.tradedSessions,
    required this.archiveSessions,
    required this.startingCapital,
    required this.modeledCost,
  });

  final int wins, losses, tradedSessions, archiveSessions;
  final String startingCapital, modeledCost;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final dark = theme.brightness == Brightness.dark;
    final winColor = dark ? const Color(0xff78dace) : const Color(0xff087660);
    final lossColor = dark ? const Color(0xfff5a492) : const Color(0xffa63d31);

    Widget measure(String value, String label) => Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(value, style: theme.textTheme.titleMedium),
        Text(label, style: theme.textTheme.bodySmall),
      ],
    );

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text('Trade outcomes', style: theme.textTheme.labelLarge),
        const SizedBox(height: 6),
        Wrap(
          alignment: WrapAlignment.spaceBetween,
          spacing: 16,
          runSpacing: 4,
          children: [
            _OutcomeLabel(color: winColor, label: '$wins wins'),
            _OutcomeLabel(color: lossColor, label: '$losses losses'),
          ],
        ),
        const SizedBox(height: 8),
        Semantics(
          label: '$wins winning trades and $losses losing trades',
          child: ClipRRect(
            borderRadius: BorderRadius.circular(5),
            child: SizedBox(
              height: 8,
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  if (wins > 0)
                    Expanded(
                      flex: wins,
                      child: ColoredBox(
                        key: const Key('backtest-wins-bar'),
                        color: winColor,
                      ),
                    ),
                  if (losses > 0)
                    Expanded(
                      flex: losses,
                      child: ColoredBox(
                        key: const Key('backtest-losses-bar'),
                        color: lossColor,
                      ),
                    ),
                ],
              ),
            ),
          ),
        ),
        const SizedBox(height: 12),
        DecoratedBox(
          decoration: BoxDecoration(
            color: colors.outlineVariant.withAlpha(30),
            borderRadius: BorderRadius.circular(8),
          ),
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: LayoutBuilder(
              builder: (_, box) {
                final cols = box.maxWidth >= 444 ? 3 : 2;
                return Wrap(
                  spacing: 12,
                  runSpacing: 10,
                  children: [
                    for (final field in [
                      measure(
                        startingCapital,
                        'Starting equity \u00b7 compounded',
                      ),
                      measure(modeledCost, 'Cost per trade \u00b7 entry value'),
                      measure(
                        '$tradedSessions / $archiveSessions',
                        'Traded / archive sessions',
                      ),
                    ])
                      SizedBox(
                        width: (box.maxWidth - (cols - 1) * 12) / cols,
                        child: field,
                      ),
                  ],
                );
              },
            ),
          ),
        ),
        const SizedBox(height: 10),
        Text(
          'Survivorship bias \u00b7 not forward-tested',
          style: theme.textTheme.labelMedium,
        ),
        Text(
          'Costs are modeled. Drawdown uses end-of-day realized equity.',
          style: theme.textTheme.bodySmall,
        ),
      ],
    );
  }
}

class _OutcomeLabel extends StatelessWidget {
  const _OutcomeLabel({required this.color, required this.label});

  final Color color;
  final String label;

  @override
  Widget build(BuildContext context) => Row(
    mainAxisSize: MainAxisSize.min,
    children: [
      SizedBox(width: 8, height: 8, child: ColoredBox(color: color)),
      const SizedBox(width: 6),
      Text(label, style: Theme.of(context).textTheme.labelLarge),
    ],
  );
}
