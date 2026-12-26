import 'package:material_ui/material_ui.dart';

import 'strategy_format.dart';

/// Shared empty signal panel for Long, Hybrid and Options Radar.
/// Readiness copy is supplied by the caller and does not imply trading access.
class StrategySignalsEmpty extends StatelessWidget {
  const StrategySignalsEmpty({super.key, required this.message});

  final String message;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(20),
    decoration: BoxDecoration(
      color: Theme.of(context).colorScheme.surfaceContainerLow,
      border: Border.all(color: Theme.of(context).colorScheme.outlineVariant),
      borderRadius: BorderRadius.circular(12),
    ),
    child: Column(
      children: [
        Container(
          width: 56,
          height: 56,
          decoration: BoxDecoration(
            shape: BoxShape.circle,
            color: Theme.of(context).colorScheme.primary.withAlpha(18),
            border: Border.all(
              color: Theme.of(context).colorScheme.primary.withAlpha(75),
            ),
          ),
          child: Icon(
            Icons.radar,
            size: 28,
            color: Theme.of(context).colorScheme.primary,
          ),
        ),
        const SizedBox(height: 12),
        Text('No signals yet', style: Theme.of(context).textTheme.titleMedium),
        const SizedBox(height: 4),
        Text(
          message,
          textAlign: TextAlign.center,
          style: Theme.of(context).textTheme.bodySmall,
        ),
      ],
    ),
  );
}

/// Reusable strategy shelf item. Its feed and evidence are independent.
class StrategyCard extends StatelessWidget {
  const StrategyCard({
    super.key,
    required this.title,
    required this.subtitle,
    required this.signals,
    this.backtest,
    this.evidenceOverride,
    this.onExpansionChanged,
  });

  final String title, subtitle;
  final Widget signals;
  final StrategyBacktest? backtest;
  final Widget? evidenceOverride;
  final ValueChanged<bool>? onExpansionChanged;

  @override
  Widget build(BuildContext context) => Card(
    margin: EdgeInsets.zero,
    child: ExpansionTile(
      key: ValueKey<String>('strategy:$title'),
      initiallyExpanded: false,
      onExpansionChanged: onExpansionChanged,
      maintainState: true,
      title: Text(title, style: Theme.of(context).textTheme.titleLarge),
      subtitle: Text(subtitle),
      childrenPadding: const EdgeInsets.fromLTRB(12, 0, 12, 12),
      children: [
        LayoutBuilder(
          builder: (_, box) {
            final evidence =
                evidenceOverride ??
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
    this.ledger,
    this.methodologyNote,
  });

  final String variant, period, winRate, trades, drawdown;
  final num net;

  final Widget? chart, ledger;
  final String? methodologyNote;
  final Widget details;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final gain = strategyPnlColor(context, net);
    final metrics = [
      (Icons.pie_chart_outline, 'Win rate', winRate),
      (Icons.receipt_long_outlined, 'Closed trades', trades),
      (Icons.show_chart, 'Max drawdown', drawdown),
    ];
    return Container(
      decoration: BoxDecoration(
        color: colors.surfaceContainerLow,
        border: Border.all(color: colors.outlineVariant),
        borderRadius: BorderRadius.circular(12),
      ),
      padding: const EdgeInsets.all(12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Icon(Icons.analytics_outlined, size: 20, color: colors.primary),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  'Historical backtest',
                  style: theme.textTheme.titleMedium,
                ),
              ),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                decoration: BoxDecoration(
                  color: colors.primary.withAlpha(18),
                  borderRadius: BorderRadius.circular(5),
                ),
                child: Text(
                  'Simulation',
                  style: theme.textTheme.labelSmall?.copyWith(
                    color: colors.primary,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 4),
          Text(period, style: theme.textTheme.bodySmall),
          const SizedBox(height: 10),
          Container(
            padding: const EdgeInsets.all(10),
            decoration: BoxDecoration(
              gradient: LinearGradient(
                begin: Alignment.topLeft,
                end: Alignment.bottomRight,
                colors: [gain.withAlpha(19), colors.surfaceContainerLow],
              ),
              borderRadius: BorderRadius.circular(8),
              border: Border.all(color: gain.withAlpha(55)),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text(
                  'Net after modeled costs',
                  style: theme.textTheme.labelMedium,
                ),
                Text(
                  strategyInr(net, signed: true),
                  key: const Key('strategy-net-result'),
                  style: theme.textTheme.headlineMedium?.copyWith(
                    fontWeight: FontWeight.w700,
                    color: gain,
                  ),
                ),
                if (chart != null) ...[
                  const SizedBox(height: 4),
                  Text(
                    'Account equity (INR)',
                    style: theme.textTheme.labelSmall,
                  ),
                  chart!,
                ],
              ],
            ),
          ),
          const SizedBox(height: 10),
          LayoutBuilder(
            builder: (_, box) {
              final cols = box.maxWidth >= 260 ? 3 : 2;
              final width = (box.maxWidth - (cols - 1) * 8) / cols;
              return Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  for (final (icon, label, value) in metrics)
                    SizedBox(
                      width: width,
                      child: Container(
                        padding: const EdgeInsets.all(8),
                        decoration: BoxDecoration(
                          color: colors.surfaceContainer,
                          borderRadius: BorderRadius.circular(8),
                          border: Border.all(
                            color: colors.outlineVariant.withAlpha(120),
                          ),
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Icon(icon, size: 16, color: colors.primary),
                            const SizedBox(height: 4),
                            FittedBox(
                              fit: BoxFit.scaleDown,
                              alignment: Alignment.centerLeft,
                              child: Text(
                                value,
                                style: theme.textTheme.titleMedium?.copyWith(
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                            ),
                            Text(label, style: theme.textTheme.labelSmall),
                          ],
                        ),
                      ),
                    ),
                ],
              );
            },
          ),
          const SizedBox(height: 12),
          ?ledger,
          const SizedBox(height: 8),
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Icon(
                Icons.info_outline,
                size: 16,
                color: colors.onSurfaceVariant,
              ),
              const SizedBox(width: 6),
              Expanded(
                child: Text(
                  methodologyNote ??
                      'In-sample only; Kite did not reproduce the result.',
                  style: theme.textTheme.bodySmall,
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),
          details,
        ],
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
    this.kiteComparison,
    this.costLabel,
    this.reportVersion,
    this.caveat,
  });

  final int wins, losses, tradedSessions, archiveSessions;
  final String startingCapital, modeledCost;
  final Map? kiteComparison;
  final String? costLabel, reportVersion, caveat;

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
        Text('Coverage & methodology', style: theme.textTheme.labelLarge),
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
                      measure(
                        modeledCost.length > 32
                            ? 'Fees + slippage'
                            : modeledCost,
                        costLabel ?? 'Cost per trade \u00b7 entry value',
                      ),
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
        Material(
          type: MaterialType.transparency,
          child: ExpansionTile(
            tilePadding: EdgeInsets.zero,
            childrenPadding: const EdgeInsets.only(bottom: 8),
            title: Text(
              'Methodology details',
              style: theme.textTheme.labelLarge,
            ),
            children: [
              if (modeledCost.length > 32)
                Text(modeledCost, style: theme.textTheme.bodySmall),
              const SizedBox(height: 6),
              Text(
                caveat ?? 'Survivorship bias \u00b7 not forward-tested \u00b7 modeled costs; realized drawdown.',
                style: theme.textTheme.bodySmall,
              ),
              if (reportVersion != null)
                Text(
                  'Report: $reportVersion',
                  style: theme.textTheme.bodySmall,
                ),
            ],
          ),
        ),
        if (kiteComparison != null) ...[
          const SizedBox(height: 8),
          ExpansionTile(
            tilePadding: EdgeInsets.zero,
            childrenPadding: EdgeInsets.zero,
            title: Text(
              "Kite replay: ${kiteComparison!['kite_completed']} completed, ${kiteComparison!['matched_date_symbol']} matched",
              style: theme.textTheme.labelMedium,
            ),
            subtitle: const Text('Not independently reproduced.'),
            children: [
              Text(
                "${kiteComparison!['archive_only']} archive-only; ${kiteComparison!['kite_only']} Kite-only. Universe: ${kiteComparison!['kite_universe']} stocks; 12 bp fees + 5/15 bp slippage; one unresolved exit. Separate date slices.",
                style: theme.textTheme.bodySmall,
              ),
            ],
          ),
        ],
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
