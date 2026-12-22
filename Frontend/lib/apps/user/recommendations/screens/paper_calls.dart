import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../data/api_recommendation_repository.dart';

class PaperCalls extends StatefulWidget {
  const PaperCalls({super.key, required this.repo});
  final ApiRecommendationRepository repo;
  @override
  State<PaperCalls> createState() => _PaperCallsState();
}

class _PaperCallsState extends State<PaperCalls> {
  List<Map<String, dynamic>> calls = [];
  Timer? timer;
  bool loading = false, placing = false, failed = false;
  bool loaded = false;
  int _revision = 0;

  @override
  void initState() {
    super.initState();
    refresh();
    timer = Timer.periodic(const Duration(seconds: 15), (_) {
      final now = DateTime.now().toUtc().add(
        const Duration(hours: 5, minutes: 30),
      );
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
    super.dispose();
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
    if (failed) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          TextButton.icon(
            onPressed: refresh,
            icon: const Icon(Icons.refresh),
            label: Text(
              calls.isEmpty
                  ? 'Paper feed unavailable. Retry'
                  : 'Showing last known paper trades. Retry',
            ),
          ),
          if (calls.isNotEmpty) _buildCards(context),
        ],
      );
    }
    if (!loaded) return const Text('Loading paper strategies...');
    if (calls.isEmpty) {
      return Row(
        children: [
          const Expanded(child: Text('No paper strategies published today.')),
          TextButton(onPressed: refresh, child: const Text('Refresh')),
        ],
      );
    }
    return _buildCards(context);
  }

  Widget _buildCards(BuildContext context) {
    return ConstrainedBox(
      constraints: BoxConstraints(
        maxHeight: MediaQuery.sizeOf(context).height * .46,
      ),
      child: ListView(
        shrinkWrap: true,
        children: [
          for (final c in calls)
            Card(
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'Buy ${c["symbol"]} · Paper trade',
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    Text('${c["organization"]} · V55 · No real money'),
                    const SizedBox(height: 8),
                    Text(
                      'Buy only at ₹${c["entry_min"]}–₹${c["entry_max"]}',
                      style: Theme.of(context).textTheme.titleSmall,
                    ),
                    Text(
                      'Stop-loss ₹${c["stop"]} · Profit target ₹${c["target"]}',
                    ),
                    const SizedBox(height: 6),
                    if (c['wallets'] case final List wallets)
                      _Wallets(
                        call: c,
                        wallets: wallets.cast<Map>(),
                        onPlace: placing || failed
                            ? null
                            : (size) => place(c['id'] as int, size),
                      )
                    else if (c['fill'] != null) ...[
                      Text('Paper trade placed · ${c["fill"]}'),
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
                        child: const Text('Place paper trade'),
                      ),
                    ] else
                      const Text('Entry closed · No trade placed'),
                    if ((c['note'] as String).trim().isNotEmpty)
                      Text('Analyst note · ${c["note"]}'),
                  ],
                ),
              ),
            ),
        ],
      ),
    );
  }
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
              child: Text('Paper trade in $count wallets'),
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
