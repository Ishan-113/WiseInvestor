import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../data/api_recommendation_repository.dart';

/// Separate research feed; existing V55 execution and exit alerts are unchanged.
class AssignedStrategySignals extends StatefulWidget {
  const AssignedStrategySignals({
    super.key,
    required this.repo,
    this.overviewOnly = false,
  });
  final ApiRecommendationRepository repo;
  final bool overviewOnly;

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
    if (strategies.isEmpty) return const SizedBox.shrink();
    final theme = Theme.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SizedBox(height: 20),
        Wrap(
          alignment: WrapAlignment.spaceBetween,
          children: [
            Text('Assigned strategies', style: theme.textTheme.titleLarge),
            TextButton.icon(
              onPressed: refresh,
              icon: const Icon(Icons.refresh),
              label: const Text('Refresh'),
            ),
          ],
        ),
        if (failed)
          const Text('Research signals unavailable. Refresh to retry.'),
        for (final strategy in strategies)
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    strategy['name'].toString(),
                    style: theme.textTheme.titleMedium,
                  ),
                  Text(
                    strategy['enabled'] == true
                        ? 'Analysis only • No automatic orders'
                        : 'Disabled • Awaiting validated data',
                  ),
                  if (!widget.overviewOnly &&
                      strategy['enabled'] == true &&
                      !failed &&
                      !signals.any((s) => s['strategy'] == strategy['code']))
                    const Text('No fresh published research signals'),
                  if (!widget.overviewOnly)
                    for (final signal in signals.where(
                      (s) => s['strategy'] == strategy['code'],
                    ))
                      _SignalCard(signal: signal),
                ],
              ),
            ),
          ),
      ],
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
