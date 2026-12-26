import 'package:material_ui/material_ui.dart';

import 'dart:math' as math;

import 'strategy_performance.dart' show performanceDate;
import 'trade_record_card.dart';

typedef V55LedgerLoader = Future<Map<String, dynamic>> Function(String kind);

typedef V55LedgerPageLoader = Future<Map<String, dynamic>> Function(
  String kind,
  int page,
  String search,
);

class V55DailyLedgerButton extends StatelessWidget {
  const V55DailyLedgerButton({super.key, required this.load, this.loadPage});
  final V55LedgerLoader load;
  final V55LedgerPageLoader? loadPage;

  @override
  Widget build(BuildContext context) => OutlinedButton.icon(
    onPressed: () => showDialog<void>(
      context: context,
      builder: (_) => V55DailyLedger(load: load, loadPage: loadPage),
    ),
    icon: const Icon(Icons.history),
    label: const Text('Daily trade records'),
  );
}

class V55DailyLedger extends StatefulWidget {
  const V55DailyLedger({super.key, required this.load, this.loadPage});
  final V55LedgerLoader load;
  final V55LedgerPageLoader? loadPage;
  @override
  State<V55DailyLedger> createState() => _V55DailyLedgerState();
}

class _V55DailyLedgerState extends State<V55DailyLedger> {
  String kind = 'daily', search = '';
  int page = 1;
  late final TextEditingController searchController = TextEditingController();
  late Future<Map<String, dynamic>> data;

  @override
  void initState() {
    super.initState();
    data = _load();
  }

  Future<Map<String, dynamic>> _load() =>
      widget.loadPage?.call(kind, page, search) ?? widget.load(kind);

  @override
  void dispose() {
    searchController.dispose();
    super.dispose();
  }

  void refresh([String? next]) => setState(() {
    if (next != null) kind = next;
    page = 1;
    data = _load();
  });

  void changePage(int next) => setState(() {
    page = next;
    if (widget.loadPage != null) data = _load();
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
                    ? 'Daily simulation · not broker fills.'
                    : kind == 'forward'
                    ? 'Virtual-wallet fills · simulation.'
                    : 'Only fills synced to your account through WiseInvestor. External/manual exits may be absent.',
              ),
              TextField(
                decoration: InputDecoration(
                  labelText: 'Filter by date (YYYY-MM-DD) or symbol',
                  suffixIcon: IconButton(
                    tooltip: 'Search trade records',
                    icon: const Icon(Icons.search),
                    onPressed: () {
                      search = searchController.text.trim().toUpperCase();
                      refresh();
                    },
                  ),
                ),
                controller: searchController,
                onChanged: (v) {
                  if (widget.loadPage == null)
                    setState(() {
                      search = v.trim().toUpperCase();
                      page = 1;
                    });
                },
                onSubmitted: (v) {
                  search = v.trim().toUpperCase();
                  refresh();
                },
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
                    final pagination = result['pagination'] as Map?;
                    final rows =
                        (result[kind == 'broker' ? 'fills' : 'trades']
                                    as List? ??
                                [])
                            .whereType<Map>()
                            .toList();
                    final sessions = (result['sessions'] as List? ?? [])
                        .whereType<Map>();
                    bool matches(Map row) =>
                        pagination != null ||
                        "${row['date'] ?? row['time'] ?? ''} ${row['ticker'] ?? row['symbol'] ?? ''}"
                            .toUpperCase()
                            .contains(search);
                    final filteredSessions = sessions
                        .where(
                          (s) =>
                              pagination != null ||
                              search.isEmpty ||
                              "${s['date']}".contains(search),
                        )
                        .toList();
                    final items = <Widget>[
                      ...rows
                          .where(matches)
                          .map(
                            (r) => kind == 'broker'
                                ? TradeRecordCard(
                                    heading: "${r['symbol']} | ${r['side']}",
                                    caption: "${r['time']} IST · Broker fill",
                                    fields: [
                                      ('Quantity', value(r, 'quantity')),
                                      ('Price', value(r, 'price')),
                                      ('Brokerage', value(r, 'brokerage')),
                                      ('Charges', value(r, 'charges')),
                                    ],
                                    details: [
                                      ('Order ID', value(r, 'broker_order_id')),
                                      ('Fill ID', value(r, 'broker_trade_id')),
                                    ],
                                  )
                                : TradeRecordCard(
                                    heading: "${r['ticker']}",
                                    caption:
                                        "${performanceDate(r['date'])} · Simulation",
                                    net: r['net'],
                                    fields: [
                                      (
                                        'Entry',
                                        "${value(r, 'entry_time')} @ ${value(r, 'entry')}",
                                      ),
                                      (
                                        'Exit',
                                        "${value(r, 'exit_time')} @ ${value(r, 'exit')}",
                                      ),
                                      ('Quantity', value(r, 'shares')),
                                      ('Exit reason', value(r, 'reason')),
                                    ],
                                    details: [
                                      ('Wallet', value(r, 'wallet')),
                                      ('Stop loss', value(r, 'stop')),
                                      ('Take profit', value(r, 'target')),
                                      (
                                        'Partial',
                                        "${value(r, 'partial_qty')} @ ${value(r, 'partial_price')} (${value(r, 'partial_time')})",
                                      ),
                                      ('Observed', value(r, 'observed')),
                                    ],
                                  ),
                          ),
                      if (kind == 'daily' && filteredSessions.isNotEmpty)
                        Card(
                          child: ExpansionTile(
                            title: Text(
                              'Session coverage (${filteredSessions.length})',
                            ),
                            children: [
                              const Padding(
                                padding: EdgeInsets.all(8),
                                child: Text(
                                  'Missing or incomplete sessions are not zero-trade days.',
                                ),
                              ),
                              for (final session in filteredSessions)
                                ListTile(
                                  title: Text(
                                    "${performanceDate(session['date'])} · ${session['status']}",
                                  ),
                                  subtitle: Text(
                                    "Recorded trades: ${session['trade_count'] ?? 'unknown'} · As of: ${session['asof'] ?? 'unavailable'}",
                                  ),
                                ),
                            ],
                          ),
                        ),
                    ];
                    final pages =
                        pagination?['pages'] as int? ??
                        math.max(1, (items.length / 20).ceil());
                    final currentPage =
                        pagination?['page'] as int? ?? page.clamp(1, pages);
                    final visible = pagination != null
                        ? items
                        : items.skip((currentPage - 1) * 20).take(20).toList();
                    return Column(
                      children: [
                        Row(
                          mainAxisAlignment: MainAxisAlignment.center,
                          children: [
                            IconButton(
                              tooltip: 'Previous trade records page',
                              onPressed: currentPage > 1
                                  ? () => changePage(currentPage - 1)
                                  : null,
                              icon: const Icon(Icons.chevron_left),
                            ),
                            Text('Page $currentPage of $pages'),
                            IconButton(
                              tooltip: 'Next trade records page',
                              onPressed: currentPage < pages
                                  ? () => changePage(currentPage + 1)
                                  : null,
                              icon: const Icon(Icons.chevron_right),
                            ),
                          ],
                        ),
                        Expanded(
                          child: visible.isEmpty
                              ? const Center(
                                  child: Text('No recorded data matches.'),
                                )
                              : ListView(children: visible),
                        ),
                      ],
                    );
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
