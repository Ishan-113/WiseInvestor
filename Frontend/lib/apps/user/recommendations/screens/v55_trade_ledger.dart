import 'package:material_ui/material_ui.dart';

typedef V55LedgerLoader = Future<Map<String, dynamic>> Function(String kind);

class V55DailyLedgerButton extends StatelessWidget {
  const V55DailyLedgerButton({super.key, required this.load});
  final V55LedgerLoader load;

  @override
  Widget build(BuildContext context) => OutlinedButton.icon(
    onPressed: () => showDialog<void>(
      context: context,
      builder: (_) => V55DailyLedger(load: load),
    ),
    icon: const Icon(Icons.history),
    label: const Text('Daily trade records'),
  );
}

class V55DailyLedger extends StatefulWidget {
  const V55DailyLedger({super.key, required this.load});
  final V55LedgerLoader load;
  @override
  State<V55DailyLedger> createState() => _V55DailyLedgerState();
}

class _V55DailyLedgerState extends State<V55DailyLedger> {
  String kind = 'daily', search = '';
  late Future<Map<String, dynamic>> data;

  @override
  void initState() {
    super.initState();
    data = widget.load(kind);
  }

  void refresh([String? next]) => setState(() {
    if (next != null) kind = next;
    data = widget.load(kind);
  });

  String value(Map row, String key) {
    final v = row[key];
    return v == null || v == ''
        ? '-'
        : v is num
        ? v.toStringAsFixed(2)
        : v.toString();
  }

  @override
  Widget build(BuildContext context) => Dialog(
    insetPadding: const EdgeInsets.all(12),
    child: ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 900),
      child: SizedBox(
        width: double.infinity,
        height: MediaQuery.sizeOf(context).height * .85,
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                children: [
                  Expanded(
                    child: Text(
                      'V55 daily trade records',
                      style: Theme.of(context).textTheme.titleLarge,
                    ),
                  ),
                  IconButton(
                    tooltip: 'Refresh records',
                    onPressed: () => refresh(),
                    icon: const Icon(Icons.refresh),
                  ),
                  IconButton(
                    tooltip: 'Close daily records',
                    onPressed: () => Navigator.pop(context),
                    icon: const Icon(Icons.close),
                  ),
                ],
              ),
              DropdownButton<String>(
                value: kind,
                isExpanded: true,
                items: const [
                  DropdownMenuItem(
                    value: 'daily',
                    child: Text('Strategy simulation (daily)'),
                  ),
                  DropdownMenuItem(
                    value: 'forward',
                    child: Text('My forward-test fills'),
                  ),
                  DropdownMenuItem(
                    value: 'broker',
                    child: Text('My recorded broker fills'),
                  ),
                ],
                onChanged: (v) {
                  if (v != null) refresh(v);
                },
              ),
              Text(
                kind == 'daily'
                    ? 'Daily scanner records, not broker executions. Missing or incomplete sessions are not zero-trade days.'
                    : kind == 'forward'
                    ? 'Your recorded virtual-wallet fills, not actual broker trades.'
                    : 'Only fills synced to your account through WiseInvestor. External/manual exits may be absent.',
              ),
              TextField(
                decoration: const InputDecoration(
                  labelText: 'Filter by date or symbol',
                ),
                onChanged: (v) =>
                    setState(() => search = v.trim().toUpperCase()),
              ),
              const SizedBox(height: 8),
              Expanded(
                child: FutureBuilder<Map<String, dynamic>>(
                  future: data,
                  builder: (context, snap) {
                    if (snap.connectionState != ConnectionState.done) {
                      return const Center(child: CircularProgressIndicator());
                    }
                    if (snap.hasError || !snap.hasData) {
                      return const Center(
                        child: Text('Daily records unavailable.'),
                      );
                    }
                    final result = snap.data!;
                    final rows =
                        (result[kind == 'broker' ? 'fills' : 'trades']
                                    as List? ??
                                [])
                            .whereType<Map>()
                            .toList();
                    final sessions = (result['sessions'] as List? ?? [])
                        .whereType<Map>();
                    bool matches(Map row) =>
                        "${row['date'] ?? row['time'] ?? ''} ${row['ticker'] ?? row['symbol'] ?? ''}"
                            .toUpperCase()
                            .contains(search);
                    final items = <Widget>[
                      if (kind == 'daily')
                        ...sessions
                            .where(
                              (s) =>
                                  search.isEmpty ||
                                  "${s['date']}".contains(search),
                            )
                            .map(
                              (s) => ListTile(
                                dense: true,
                                title: Text("${s['date']} | ${s['status']}"),
                                subtitle: Text(
                                  "Recorded trades: ${s['trade_count'] ?? 'unknown'} | As of: ${s['asof'] ?? 'unavailable'}",
                                ),
                              ),
                            ),
                      ...rows
                          .where(matches)
                          .map(
                            (r) => Card(
                              child: ListTile(
                                title: Text(
                                  kind != 'broker'
                                      ? "${r['date']} | ${r['ticker']}"
                                      : "${r['symbol']} | ${r['side']}",
                                ),
                                subtitle: Text(
                                  kind != 'broker'
                                      ? "Entry ${value(r, 'entry_time')} @ ${value(r, 'entry')} | Qty ${r['shares']} | Wallet ${value(r, 'wallet')}\nExit ${value(r, 'exit_time')} @ ${value(r, 'exit')} | ${r['reason']}\nSL ${value(r, 'stop')} | TP ${value(r, 'target')} | Partial ${value(r, 'partial_qty')} @ ${value(r, 'partial_price')} (${value(r, 'partial_time')})\nNet INR ${value(r, 'net')} | Observed ${value(r, 'observed')}"
                                      : "${r['time']} (IST) | Qty ${r['quantity']} @ ${r['price']}\nOrder ${r['broker_order_id']} | Fill ${r['broker_trade_id']}\nBrokerage ${r['brokerage']} | Charges ${r['charges']}",
                                ),
                                isThreeLine: true,
                              ),
                            ),
                          ),
                    ];
                    return items.isEmpty
                        ? const Center(child: Text('No recorded data matches.'))
                        : ListView(children: items);
                  },
                ),
              ),
            ],
          ),
        ),
      ),
    ),
  );
}
