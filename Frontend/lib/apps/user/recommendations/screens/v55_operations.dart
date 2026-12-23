import 'package:material_ui/material_ui.dart';

typedef OperationsLoader = Future<Map<String, dynamic>> Function(String? date);

String _display(dynamic value) => value == null ? '-' : value.toString();
String _money(dynamic value) => value == null ? 'Unverified' : 'INR $value';
String _time(dynamic stamp) {
  if (stamp == null) return '-';
  final text = stamp.toString();
  return text.replaceFirst('T', ' ').replaceFirst('+05:30', ' IST');
}

Map _map(dynamic value) => value is Map ? value : const {};
List<Map> _rows(dynamic value) =>
    value is List ? value.whereType<Map>().toList() : [];

class V55OperationsButton extends StatelessWidget {
  const V55OperationsButton({super.key, required this.load});
  final OperationsLoader load;
  @override
  Widget build(BuildContext context) => TextButton(
    onPressed: () => showDialog<void>(
      context: context,
      builder: (_) => _OperationsDialog(load: load),
    ),
    child: const Text('Trade details'),
  );
}

class _OperationsDialog extends StatefulWidget {
  const _OperationsDialog({required this.load});
  final OperationsLoader load;
  @override
  State<_OperationsDialog> createState() => _OperationsDialogState();
}

class _OperationsDialogState extends State<_OperationsDialog> {
  final day = TextEditingController();
  late Future<Map<String, dynamic>> current;
  @override
  void initState() {
    super.initState();
    current = widget.load(null);
  }

  @override
  void dispose() {
    day.dispose();
    super.dispose();
  }

  void reload() {
    final request = widget.load(
      day.text.trim().isEmpty ? null : day.text.trim(),
    );
    setState(() {
      current = request;
    });
  }

  @override
  Widget build(BuildContext context) => Dialog(
    backgroundColor: Theme.of(context).colorScheme.surface,
    insetPadding: const EdgeInsets.all(12),
    child: ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 1000),
      child: SizedBox(
        height: MediaQuery.sizeOf(context).height * .90,
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                children: [
                  Expanded(
                    child: Text(
                      'V55 trade lifecycle',
                      style: Theme.of(context).textTheme.titleLarge,
                    ),
                  ),
                  IconButton(
                    tooltip: 'Close operations',
                    icon: const Icon(Icons.close),
                    onPressed: () => Navigator.of(context).pop(),
                  ),
                ],
              ),
              Wrap(
                spacing: 8,
                runSpacing: 6,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: [
                  SizedBox(
                    width: 170,
                    child: TextField(
                      controller: day,
                      decoration: const InputDecoration(
                        labelText: 'Session date',
                        hintText: 'YYYY-MM-DD',
                        isDense: true,
                        border: OutlineInputBorder(),
                      ),
                      onSubmitted: (_) => reload(),
                    ),
                  ),
                  FilledButton.icon(
                    onPressed: reload,
                    icon: const Icon(Icons.refresh),
                    label: const Text('Load session'),
                  ),
                  TextButton(
                    onPressed: () {
                      day.clear();
                      reload();
                    },
                    child: const Text('Today'),
                  ),
                ],
              ),
              const SizedBox(height: 8),
              Expanded(
                child: FutureBuilder<Map<String, dynamic>>(
                  future: current,
                  builder: (context, snapshot) {
                    if (snapshot.connectionState == ConnectionState.waiting)
                      return const Center(child: CircularProgressIndicator());
                    if (snapshot.hasError || !snapshot.hasData)
                      return const Center(
                        child: Text(
                          'Operations data unavailable. Check the backend or date.',
                        ),
                      );
                    final data = snapshot.data!;
                    final life = _map(data['lifecycle']);
                    final signals = _rows(data['signals']);
                    final entries = _rows(life['executions']);
                    final simulations = _rows(life['simulations']);
                    return ListView(
                      children: [
                        _section(context, 'Trade lifecycle', Icons.timeline, [
                          Text(
                            '${signals.length} published signals | ${entries.length} recorded entry attempts',
                          ),
                          if (signals.isEmpty)
                            const Text('No published signals for this date.'),
                          for (final signal in signals)
                            ListTile(
                              dense: true,
                              contentPadding: EdgeInsets.zero,
                              leading: const Icon(Icons.flag_outlined),
                              title: Text(
                                '${signal['symbol']} | Signal published',
                              ),
                              subtitle: Text(_time(signal['published_at'])),
                            ),
                          if (entries.isEmpty)
                            const Text(
                              'No broker entry attempts recorded for your account.',
                            ),
                          for (final row in entries)
                            Container(
                              margin: const EdgeInsets.symmetric(vertical: 4),
                              padding: const EdgeInsets.all(10),
                              decoration: BoxDecoration(
                                border: Border.all(
                                  color: Theme.of(context)
                                      .colorScheme
                                      .outlineVariant,
                                ),
                                borderRadius: BorderRadius.circular(8),
                              ),
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    '${row['symbol']} | ${row['state']}',
                                    style: Theme.of(context)
                                        .textTheme
                                        .titleSmall,
                                  ),
                                  Text(
                                    'Requested: ${row['qty']} | Exchange-confirmed: ${row['confirmed_fill_qty']}',
                                  ),
                                  Text(
                                    'Planned price risk: ${_money(row['planned_risk'])}',
                                  ),
                                  Text(
                                    'SL ${_display(row['stop'])} | TP ${_display(row['target'])}',
                                  ),
                                  Text(
                                    '${row['exit_status']} | Realized P&L: ${_money(row['realized_pnl'])}',
                                  ),
                                  for (final order in _rows(row['orders']))
                                    Text(
                                      'Broker record: ${order['status']} | ${_time(order['updated_at'])}',
                                      style: Theme.of(context)
                                          .textTheme
                                          .bodySmall,
                                    ),
                                ],
                              ),
                            ),
                          const SizedBox(height: 6),
                          Text(
                            _display(life['note']),
                            style: Theme.of(context).textTheme.bodySmall,
                          ),
                          const Divider(),
                          Text(
                            'Forward simulation | INR 100,000 reference',
                            style: Theme.of(context).textTheme.titleSmall,
                          ),
                          if (simulations.isEmpty)
                            const Text('No recorded reference-account trades.'),
                          for (final row in simulations)
                            Text(
                              '${row['symbol']} | ${row['state']} | Risk ${_money(row['planned_risk'])} | Net ${_money(row['net'])}',
                            ),
                        ]),
                        _section(
                          context,
                          'Daily backend report',
                          Icons.inventory_2_outlined,
                          [
                            Text(
                              data['report_saved'] == true
                                  ? 'Archived: ${_time(data['report_generated_at'])}'
                                  : 'Not archived yet. The local scheduler exports after 15:30 IST.',
                            ),
                            const Text(
                              'Reports keep scanner evidence, published signals and your private execution records separate. Unreconciled exits stay unverified.',
                            ),
                          ],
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

  Widget _section(
    BuildContext context,
    String title,
    IconData icon,
    List<Widget> children,
  ) => Card(
    margin: const EdgeInsets.only(bottom: 10),
    child: Padding(
      padding: const EdgeInsets.all(12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Icon(icon, size: 20),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  title,
                  style: Theme.of(context).textTheme.titleMedium,
                ),
              ),
            ],
          ),
          const SizedBox(height: 10),
          ...children,
        ],
      ),
    ),
  );
}
