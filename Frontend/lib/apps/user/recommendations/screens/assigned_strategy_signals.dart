import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../data/api_recommendation_repository.dart';

/// Separate research feed; existing V55 execution and exit alerts are unchanged.
class AssignedStrategySignals extends StatefulWidget {
  const AssignedStrategySignals({super.key, required this.repo});
  final ApiRecommendationRepository repo;

  @override
  State<AssignedStrategySignals> createState() =>
      _AssignedStrategySignalsState();
}

class _AssignedStrategySignalsState extends State<AssignedStrategySignals> {
  Timer? timer;
  List<Map> strategies = [];
  List<Map> signals = [];
  bool busy = false;
  bool failed = false;

  @override
  void initState() {
    super.initState();
    refresh();
    timer = Timer.periodic(const Duration(seconds: 30), (_) => refresh());
  }

  @override
  void dispose() {
    timer?.cancel();
    super.dispose();
  }

  Future<void> refresh() async {
    if (busy) return;
    busy = true;
    try {
      final data = await widget.repo.assignedStrategySignals();
      if (!mounted) return;
      setState(() {
        strategies = (data['strategies'] as List? ?? [])
            .whereType<Map>()
            .toList();
        signals = (data['signals'] as List? ?? []).whereType<Map>().toList();
        failed = false;
      });
    } catch (_) {
      if (mounted)
        setState(() {
          signals = [];
          failed = true;
        });
    } finally {
      busy = false;
    }
  }

  @override
  Widget build(BuildContext context) {
    if (strategies.isEmpty && !failed) return const SizedBox.shrink();
    final now = DateTime.now();
    final freshSignals = signals.where((signal) {
      final expiry = DateTime.tryParse(signal['expires_at'].toString());
      return expiry != null && expiry.isAfter(now);
    }).toList();
    final theme = Theme.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SizedBox(height: 20),
        const Divider(),
        const SizedBox(height: 12),
        Text('Other strategy signals', style: theme.textTheme.titleLarge),
        const SizedBox(height: 4),
        Text(
          'Research review only. Not actionable orders.',
          style: theme.textTheme.bodySmall,
        ),
        const SizedBox(height: 12),
        if (failed)
          TextButton.icon(
            onPressed: refresh,
            icon: const Icon(Icons.refresh),
            label: const Text(
              'Research signals unavailable. Refresh to retry.',
            ),
          ),
        for (final strategy in strategies)
          _ResearchStrategyCard(
            strategy: strategy,
            signals: failed || strategy['enabled'] != true
                ? const []
                : freshSignals
                      .where((s) => s['strategy'] == strategy['code'])
                      .toList(),
            failed: failed,
          ),
      ],
    );
  }
}

class _ResearchStrategyCard extends StatelessWidget {
  const _ResearchStrategyCard({
    required this.strategy,
    required this.signals,
    required this.failed,
  });

  final Map strategy;
  final List<Map> signals;
  final bool failed;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final enabled = strategy['enabled'] == true;
    final title = Row(
      children: [
        Container(
          width: 44,
          height: 44,
          decoration: BoxDecoration(
            color: colors.secondaryContainer,
            borderRadius: BorderRadius.circular(10),
          ),
          child: Icon(
            Icons.stacked_line_chart,
            color: colors.onSecondaryContainer,
          ),
        ),
        const SizedBox(width: 12),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                strategy['name'].toString(),
                style: theme.textTheme.titleMedium,
              ),
              const SizedBox(height: 3),
              Text(
                enabled
                    ? (signals.isEmpty
                          ? 'No fresh published research signals'
                          : 'Research only')
                    : 'Strategy not available for execution.',
                style: theme.textTheme.bodySmall,
              ),
            ],
          ),
        ),
        const SizedBox(width: 8),
        Container(
          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
          decoration: BoxDecoration(
            color: enabled
                ? colors.secondaryContainer
                : colors.surfaceContainerHighest,
            borderRadius: BorderRadius.circular(6),
            border: Border.all(color: colors.outlineVariant),
          ),
          child: Text(
            enabled ? '${signals.length} published' : 'Research only',
            style: theme.textTheme.labelMedium,
          ),
        ),
      ],
    );
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: Card(
        margin: EdgeInsets.zero,
        child: enabled && signals.isNotEmpty && !failed
            ? ExpansionTile(
                key: PageStorageKey<String>('research:${strategy['code']}'),
                initiallyExpanded: true,
                title: title,
                childrenPadding: const EdgeInsets.fromLTRB(12, 0, 12, 12),
                expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  for (final signal in signals) _SignalCard(signal: signal),
                ],
              )
            : Padding(padding: const EdgeInsets.all(16), child: title),
      ),
    );
  }
}

class _SignalCard extends StatelessWidget {
  const _SignalCard({required this.signal});
  final Map signal;

  @override
  Widget build(BuildContext context) {
    final result = signal['result'] as Map? ?? {};
    final best = result['best'] as Map? ?? {};
    final expiry = DateTime.tryParse(signal['expires_at'].toString());
    final fresh = expiry != null && expiry.isAfter(DateTime.now());
    if (!fresh) return const SizedBox.shrink();
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              "${signal['symbol']} • ${best['name'] ?? 'Research signal'}",
              style: Theme.of(context).textTheme.titleMedium,
            ),
            Text(
              "Expiry ${result['expiry']} | ${result['confidence']}% rule agreement",
            ),
            const Text(
              'Confidence is not a win probability. Expiry payoff is modeled, not a backtest.',
            ),
            const Divider(),
            Text("Net credit per unit: ₹${best['credit']}"),
            Text(
              "Max profit per lot: ₹${best['max_profit']}   Max loss: ₹${best['max_loss']}",
            ),
            Text(
              "Lot size: ${best['lot_size']}   Breakevens: ${(best['breakevens'] as List? ?? []).join(' / ')}",
            ),
            const SizedBox(height: 8),
            for (final leg in (best['legs'] as List? ?? []).whereType<Map>())
              Text("${leg['side']} ${leg['contract']} • ₹${leg['premium']}"),
            const SizedBox(height: 8),
            const Text(
              'Margin and actual execution are not verified. Research review only.',
            ),
          ],
        ),
      ),
    );
  }
}
