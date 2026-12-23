import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../data/api_recommendation_repository.dart';
import 'strategy_card.dart';
import 'v55_equity_curve.dart';
import 'v55_trade_ledger.dart';
import 'strategy_performance.dart';
import 'v55_operations.dart';

class PaperCalls extends StatefulWidget {
  const PaperCalls({super.key, required this.repo, this.onReviewOrder});
  final ApiRecommendationRepository repo;
  final ValueChanged<int>? onReviewOrder;
  @override
  State<PaperCalls> createState() => _PaperCallsState();
}

class _PaperCallsState extends State<PaperCalls> {
  List<Map<String, dynamic>> calls = [];
  Timer? timer, exitTimer;
  List<Map> monitored = [];
  bool exitUnavailable = false, exitLoading = false;
  final Set<String> announced = {};

  bool loading = false, placing = false, failed = false;
  bool loaded = false;
  int _revision = 0;
  late Future<Map<String, dynamic>> archive;
  late Future<Map<String, dynamic>> operations;
  Future<Map<String, dynamic>> loadOperations(String? date) async =>
      widget.repo.v55Operations(date);

  @override
  void initState() {
    super.initState();
    archive = widget.repo.v55Ledger("archive");
    operations = loadOperations(null);
    refresh();
    if (widget.onReviewOrder != null) {
      refreshExits();
      exitTimer = Timer.periodic(
        const Duration(seconds: 30),
        (_) => refreshExits(),
      );
    }
    timer = Timer.periodic(const Duration(seconds: 15), (_) {
      final now = DateTime.now().toUtc().add(
        const Duration(hours: 5, minutes: 30),
      );
      if (mounted && now.hour == 9 && now.minute <= 45) {
        setState(() {
          operations = loadOperations(null);
        });
      }
      final watching = calls.any(
        (c) => ((c['wallets'] as List?) ?? [c]).any(
          (w) => w['fill'] != null && w['settlement']?['net'] == null,
        ),
      );
      if (!placing &&
          (watching ||
              (now.hour == 9 && now.minute >= 30 && now.minute <= 41))) {
        refresh();
      }
    });
  }

  @override
  void dispose() {
    timer?.cancel();
    exitTimer?.cancel();
    super.dispose();
  }

  Future<void> refreshExits() async {
    if (exitLoading) return;
    exitLoading = true;
    try {
      final state = await widget.repo.v55ExitAlerts();
      if (!mounted) return;
      final rows = (state['positions'] as List).whereType<Map>().toList();
      final newAlerts = <String>[];
      for (final row in rows) {
        for (final trigger in (row['triggers'] as List? ?? const [])) {
          if (announced.add('${row['id']}:$trigger')) {
            newAlerts.add('${row['symbol']}: $trigger');
          }
        }
      }
      setState(() {
        monitored = rows;
        exitUnavailable = state['unavailable'] == true;
      });
      if (newAlerts.isNotEmpty && ModalRoute.of(context)?.isCurrent == true) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              '${newAlerts.join(' / ')}. Review your position in Kite.',
            ),
          ),
        );
      }
    } catch (_) {
      if (mounted) {
        setState(() {
          monitored = [];
          exitUnavailable = true;
        });
      }
    } finally {
      exitLoading = false;
    }
  }

  Future<void> refresh() async {
    if (loading) return;
    loading = true;
    final revision = ++_revision;
    try {
      final rows = await widget.repo.paperCalls();
      if (mounted && revision == _revision) {
        setState(() {
          calls = rows;
          failed = false;
          loaded = true;
        });
      }
    } catch (_) {
      if (mounted && revision == _revision) {
        setState(() => failed = true);
      }
    } finally {
      if (revision == _revision) loading = false;
    }
  }

  Future<void> place(int id, [Object wallet = 100000]) async {
    if (placing || failed) return;
    // Discard any background response started before the placement.
    _revision++;
    loading = false;
    setState(() => placing = true);
    try {
      await widget.repo.placePaper(id, wallet: wallet);
    } catch (_) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text(
              'Trade unconfirmed. Check the refreshed card before trying again.',
            ),
          ),
        );
      }
    } finally {
      if (mounted) {
        await refresh();
        if (mounted) setState(() => placing = false);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final content = StrategyCard(
      title: 'V55 Long',
      subtitle: 'NSE cash equity · Intraday',
      backtest: null,
      evidenceOverride: FutureBuilder<Map<String, dynamic>>(
        future: archive,
        builder: (context, snapshot) {
          if (snapshot.hasError) {
            return Column(
              children: [
                const Text('Historical backtest unavailable'),
                TextButton(
                  onPressed: () => setState(() {
                    archive = widget.repo.v55Ledger('archive');
                  }),
                  child: const Text('Retry'),
                ),
                StrategyPerformanceButton(
                  load: widget.repo.strategyPerformance,
                ),
                V55DailyLedgerButton(load: widget.repo.v55Ledger),
              ],
            );
          }
          if (!snapshot.hasData) {
            return const Center(child: CircularProgressIndicator());
          }
          final a = snapshot.data!;
          final count = (a['trades'] as List).length;
          final wins = a['wins'] as int;
          final points = (a['equity_points'] as List)
              .map((r) => ((r[0] as num).toInt(), (r[1] as num).toInt()))
              .toList();
          String rupees(num n) => '\u20b9${n.round()}';
          return StrategyBacktest(
            variant: a['strategy'] as String,
            period: "${a['archive_start']} - ${a['archive_end']}",
            net: "+${rupees(a['net_inr'] as num)}",
            winRate: "${(100 * wins / count).toStringAsFixed(1)}%",
            trades: count.toString(),
            chart: V55EquityCurve(
              points: points,
              start: a["archive_start"] as String,
            ),
            ledger: Wrap(
              spacing: 8,
              runSpacing: 6,
              children: [
                StrategyPerformanceButton(
                  load: widget.repo.strategyPerformance,
                ),
                V55DailyLedgerButton(load: widget.repo.v55Ledger),
              ],
            ),
            drawdown: rupees(a['max_drawdown_inr'] as num),
            details: BacktestBreakdown(
              wins: wins,
              losses: a['losses'] as int,
              tradedSessions: a['traded_sessions'] as int,
              archiveSessions: a['archive_sessions'] as int,
              startingCapital: rupees(a['starting_capital_inr'] as num),
              modeledCost:
                  '${(a['modeled_cost_pct'] as num).toStringAsFixed(2)}%',
              kiteComparison: a['kite_comparison'] as Map?,
            ),
          );
        },
      ),
      signals: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (calls.isNotEmpty) _buildSignals(context),
          V55OperationsPanel(current: operations, load: loadOperations),
          if (calls.isEmpty) _buildSignals(context),
        ],
      ),
    );
    return LayoutBuilder(
      builder: (_, constraints) => constraints.hasBoundedHeight
          ? SingleChildScrollView(child: content)
          : content,
    );
  }

  Widget _buildSignals(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      if (exitUnavailable)
        const Text('Live exit monitoring unavailable. Check Kite.'),
      for (final open in monitored)
        Card(
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  '${open['symbol']} • ${open['quantity']} confirmed shares',
                ),
                Text(
                  '${open['account']} · Stop ${open['stop']} · Target ${open['target']}',
                ),
                if (open['quote_fresh'] != true)
                  const Text('Kite price is stale. Check Positions.'),
                if (open['quote_fresh'] == true && open['sma_checked'] != true)
                  const Text('Waiting for a verified SMA9 close.'),
                for (final trigger in (open['triggers'] as List? ?? const []))
                  Text(
                    '$trigger · Review exit in Kite',
                    style: Theme.of(context).textTheme.titleSmall,
                  ),
              ],
            ),
          ),
        ),
      Wrap(
        alignment: WrapAlignment.spaceBetween,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: [
          Text(
            'Today’s signals',
            style: Theme.of(context).textTheme.titleMedium,
          ),
          TextButton.icon(
            onPressed: () {
              setState(() {
                operations = loadOperations(null);
              });
              refresh();
            },
            icon: Icon(failed ? Icons.warning_amber : Icons.refresh),
            label: Text(failed ? 'Retry' : 'Refresh'),
          ),
        ],
      ),
      if (failed)
        Text(
          calls.isEmpty
              ? 'Signal feed unavailable.'
              : 'Showing last known simulated trades.',
        )
      else if (!loaded)
        const Text('Loading strategies...')
      else if (calls.isEmpty)
        Container(
          padding: const EdgeInsets.all(20),
          decoration: BoxDecoration(
            color: Theme.of(context).colorScheme.surfaceContainerLow,
            border: Border.all(
              color: Theme.of(context).colorScheme.outlineVariant,
            ),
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
              Text(
                'No signals yet',
                style: Theme.of(context).textTheme.titleMedium,
              ),
              const SizedBox(height: 4),
              Text(
                'Published signals appear here.',
                textAlign: TextAlign.center,
                style: Theme.of(context).textTheme.bodySmall,
              ),
            ],
          ),
        ),
      for (final c in calls)
        Card(
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Wrap(
                  alignment: WrapAlignment.spaceBetween,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  spacing: 12,
                  children: [
                    Text(
                      c['symbol'].toString(),
                      style: Theme.of(context).textTheme.titleLarge,
                    ),
                    Chip(
                      label: Text(
                        c['window_open'] == true || c['active'] == true
                            ? 'Simulation open'
                            : 'Entry window closed',
                      ),
                    ),
                  ],
                ),
                Text('NSE / V55 / ${c["organization"]}'),
                const SizedBox(height: 10),
                Wrap(
                  spacing: 24,
                  runSpacing: 8,
                  children: [
                    _Price(
                      'Entry range',
                      '\u20b9${c["entry_min"]} - \u20b9${c["entry_max"]}',
                    ),
                    _Price('Stop-loss', '\u20b9${c["stop"]}'),
                    _Price('Target', '\u20b9${c["target"]}'),
                  ],
                ),
                const Divider(),
                if (c['wallets'] case final List wallets)
                  _Wallets(
                    call: c,
                    wallets: wallets.cast<Map>(),
                    onPlace: placing || failed
                        ? null
                        : (size) => place(c['id'] as int, size),
                  )
                else if (c['fill'] != null) ...[
                  Text('Simulated fill · ${c["fill"]}'),
                  if (c['settlement'] case final Map result)
                    _PaperResult(result, c['day_summary'] as Map?),
                ] else if (c['active'] == true) ...[
                  const Text(
                    'Enter before 9:40 AM IST. Price must be in range.',
                  ),
                  FilledButton(
                    onPressed: placing || failed
                        ? null
                        : () => place(c['id'] as int),
                    child: const Text('Simulate entry'),
                  ),
                ] else
                  const Text('Entry closed · No trade placed'),
                if (!failed)
                  if (c['live_review_id'] case final int id)
                    if (widget.onReviewOrder != null)
                      OutlinedButton(
                        onPressed: () => widget.onReviewOrder!(id),
                        child: const Text('Review live order'),
                      ),
                if ((c['note'] as String).trim().isNotEmpty)
                  Text('Analyst note · ${c["note"]}'),
              ],
            ),
          ),
        ),
    ],
  );
}

class _Price extends StatelessWidget {
  const _Price(this.label, this.value);
  final String label, value;
  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Text(label, style: Theme.of(context).textTheme.labelMedium),
      Text(value, style: Theme.of(context).textTheme.titleSmall),
    ],
  );
}

class _Wallets extends StatelessWidget {
  const _Wallets({
    required this.call,
    required this.wallets,
    required this.onPlace,
  });
  final Map call;
  final List<Map> wallets;
  final ValueChanged<Object>? onPlace;

  bool eligible(Map w) =>
      call['window_open'] == true &&
      w['fill'] == null &&
      w['blocked'] != true &&
      w['day_summary']['closed'] + w['day_summary']['open'] < 3;

  @override
  Widget build(BuildContext context) {
    final count = wallets.where(eligible).length;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (count > 0) ...[
          const Text('0.5% risk per wallet · Enter before 9:40 AM IST'),
          if (count > 1)
            FilledButton(
              onPressed: onPlace == null ? null : () => onPlace!('all'),
              child: Text('Simulate entry in $count wallets'),
            ),
          Text(
            'Estimated shares at ₹${call["entry_max"]}. Actual size uses the fill price.',
          ),
        ] else if (wallets.every((w) => w['fill'] == null))
          const Text('No entry available'),
        for (final w in wallets)
          ExpansionTile(
            tilePadding: EdgeInsets.zero,
            title: Text(
              '₹${w["wallet"] ~/ 1000}k · ${w["fill"] ?? (eligible(w) ? "~${w['preview']} shares" : "No entry")}',
            ),
            subtitle: Text(
              w['settlement']?['net'] != null
                  ? 'Closed · Net ₹${w["settlement"]["net"]}'
                  : w['settlement']?['stale'] == true || w['blocked'] == true
                  ? 'Exit unconfirmed'
                  : w['fill'] != null
                  ? 'Open · ${w["settlement"]?["remaining"] ?? "Tracking"}'
                  : 'Available ₹${w["cash"]}',
            ),
            expandedCrossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('Balance ₹${w["balance"]} · Available ₹${w["cash"]}'),
              Text(
                'Reserved ₹${w["deployed"]} · Next risk budget ₹${w["risk"]}',
              ),
              if (eligible(w))
                OutlinedButton(
                  onPressed: onPlace == null
                      ? null
                      : () => onPlace!(w['wallet']),
                  child: const Text('Trade this wallet only'),
                ),
              if (w['settlement'] case final Map result) ...[
                if (result['unrealized'] != null)
                  Text(
                    'Unrealised ₹${result["unrealized"]} · ₹${result["mark"]} at ${result["mark_time"]} IST',
                  ),
                _PaperResult(result, w['day_summary'] as Map?),
              ],
            ],
          ),
      ],
    );
  }
}

class _PaperResult extends StatelessWidget {
  const _PaperResult(this.result, this.day);
  final Map result;
  final Map? day;

  @override
  Widget build(BuildContext context) {
    final closed = result['net'] != null;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (result['partial_qty'] != null)
          Text(
            'Partial exit · ${result["partial_qty"]} @ ₹${result["partial_price"]} · ${result["partial_time"]} IST',
          ),
        if (closed) ...[
          Text(
            'Closed · ${result["exit_qty"]} @ ₹${result["exit_price"]} · ${result["exit_time"]} IST · ${result["reason"].toString().replaceAll("_", " ")}',
          ),
          Text(
            'Gross ₹${result["gross"]} · Estimated costs ₹${result["costs"]}',
          ),
          Text(
            'Net P&L ₹${result["net"]}',
            style: Theme.of(context).textTheme.titleMedium,
          ),
        ] else if (result['stale'] == true)
          const Text('Updates interrupted · Exit unconfirmed')
        else
          Text(
            'Open · Tracking automatic exit${result["remaining"] == null ? "" : " · ${result["remaining"]} shares"}',
          ),
        if (day != null)
          Text(
            'Today · ${day!["closed"]} closed · ${day!["open"]} open · Closed trades net ₹${day!["net"]}',
          ),
      ],
    );
  }
}
