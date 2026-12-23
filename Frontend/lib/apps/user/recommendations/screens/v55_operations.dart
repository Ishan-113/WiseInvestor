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

class V55OperationsPanel extends StatelessWidget {
  const V55OperationsPanel({
    super.key,
    required this.current,
    required this.load,
  });
  final Future<Map<String, dynamic>> current;
  final OperationsLoader load;

  @override
  Widget build(BuildContext context) => FutureBuilder<Map<String, dynamic>>(
    future: current,
    builder: (context, snapshot) {
      final theme = Theme.of(context);
      final scan = _map(snapshot.data?['scanner']);
      final counts = _map(scan['counts']);
      final state = snapshot.hasError
          ? 'Unavailable'
          : scan.isEmpty
          ? 'Loading'
          : _display(scan['status']);
      final bad = [
        'Unavailable',
        'failed',
        'invalid',
        'interrupted',
        'delayed',
      ].contains(state);
      final color = bad ? theme.colorScheme.error : theme.colorScheme.primary;
      final lifecycle = _map(snapshot.data?['lifecycle']);
      final attempts = _rows(lifecycle['executions']);
      return Card(
        margin: const EdgeInsets.only(bottom: 12),
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                children: [
                  Icon(Icons.radar, size: 20, color: color),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      'Scanner health',
                      style: theme.textTheme.titleMedium,
                    ),
                  ),
                  Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 7,
                      vertical: 4,
                    ),
                    decoration: BoxDecoration(
                      color: color.withAlpha(20),
                      borderRadius: BorderRadius.circular(6),
                    ),
                    child: Text(
                      state.replaceAll('_', ' ').toUpperCase(),
                      style: theme.textTheme.labelSmall?.copyWith(color: color),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 8),
              Text(
                _display(
                  _map(scan['progress'])['message'] ??
                      (state == 'complete'
                          ? 'Session completed | saved journal'
                          : 'Waiting for scanner telemetry'),
                ),
                style: theme.textTheme.bodySmall,
              ),
              Text(
                'Processed through: ${_time(scan['asof'])}',
                style: theme.textTheme.bodySmall,
              ),
              const SizedBox(height: 8),
              Wrap(
                spacing: 8,
                runSpacing: 4,
                children: [
                  _metric(context, 'Checked', scan['checked']),
                  _metric(context, 'Shortlisted', counts['Shortlisted']),
                  _metric(context, 'Signals', scan['signal_count']),
                  _metric(
                    context,
                    'My attempts',
                    snapshot.hasData ? attempts.length : null,
                  ),
                ],
              ),
              const SizedBox(height: 12),
              Text('Shortlisted stocks', style: theme.textTheme.titleSmall),
              if (scan['shortlist'] == null)
                Text(
                  'Shortlist not available yet.',
                  style: theme.textTheme.bodySmall,
                )
              else if (_rows(scan['shortlist']).isEmpty)
                Text('No stocks qualified.', style: theme.textTheme.bodySmall),
              for (final row in _rows(scan['shortlist']))
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 5),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Icon(
                        row['stage'] == 'Entered'
                            ? Icons.check_circle_outline
                            : Icons.remove_circle_outline,
                        size: 18,
                        color: row['stage'] == 'Entered'
                            ? theme.colorScheme.primary
                            : theme.colorScheme.onSurfaceVariant,
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              _display(row['symbol']),
                              style: theme.textTheme.titleSmall,
                            ),
                            Text(
                              _display(row['reason'])
                                  .replaceAll('Paper entry', 'Simulated entry'),
                              style: theme.textTheme.bodySmall,
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
              const SizedBox(height: 6),
              OutlinedButton.icon(
                icon: const Icon(Icons.monitor_heart_outlined),
                label: const Text('Scanner & trade lifecycle'),
                onPressed: () => showDialog<void>(
                  context: context,
                  builder: (_) => _OperationsDialog(load: load),
                ),
              ),
            ],
          ),
        ),
      );
    },
  );

  Widget _metric(BuildContext context, String label, dynamic value) =>
      Container(
        padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 6),
        decoration: BoxDecoration(
          color: Theme.of(context).colorScheme.surfaceContainerHigh,
          borderRadius: BorderRadius.circular(6),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              _display(value),
              style: Theme.of(context).textTheme.titleMedium,
            ),
            Text(label, style: Theme.of(context).textTheme.labelSmall),
          ],
        ),
      );
}

class _OperationsDialog extends StatefulWidget {
  const _OperationsDialog({required this.load});
  final OperationsLoader load;
  @override
  State<_OperationsDialog> createState() => _OperationsDialogState();
}

class _OperationsDialogState extends State<_OperationsDialog> {
  final day = TextEditingController(), query = TextEditingController();
  late Future<Map<String, dynamic>> current;
  String filter = '';
  @override
  void initState() {
    super.initState();
    current = widget.load(null);
  }

  @override
  void dispose() {
    day.dispose();
    query.dispose();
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
                      'V55 operations',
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
                    final scan = _map(data['scanner']);
                    final counts = _map(scan['counts']);
                    final ready = _map(data['readiness']);
                    final life = _map(data['lifecycle']);
                    final groups = _rows(scan['groups']);
                    final signals = _rows(data['signals']);
                    final entries = _rows(life['executions']);
                    final simulations = _rows(life['simulations']);
                    final search = filter.trim().toUpperCase();
                    return ListView(
                      children: [
                        _section(context, 'Scanner status', Icons.radar, [
                          Text(
                            '${scan['date']} | ${_display(scan['status']).replaceAll('_', ' ')}',
                          ),
                          Text('Latest processed data: ${_time(scan['asof'])}'),
                          Text(
                            'Progress: ${_display(_map(scan['progress'])['message'])}',
                          ),
                          Text(
                            'Progress updated: ${_time(_map(scan['progress'])['at'])}',
                          ),
                          Text(
                            'Last completed session: ${_display(scan['last_completed'])}',
                          ),
                          const SizedBox(height: 8),
                          Wrap(
                            spacing: 12,
                            runSpacing: 6,
                            children: [
                              for (final key in [
                                'Scanned',
                                'Price passed',
                                'Volume passed',
                                'Gain passed',
                                'Shortlisted',
                                'Entered',
                              ])
                                Chip(
                                  label: Text('$key: ${_display(counts[key])}'),
                                ),
                              Chip(
                                label: Text(
                                  'Missing quotes: ${_display(scan['missing_quotes'])}',
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 10),
                          TextField(
                            controller: query,
                            onChanged: (v) => setState(() => filter = v),
                            decoration: const InputDecoration(
                              prefixIcon: Icon(Icons.search),
                              labelText: 'Search stock or rejection reason',
                              isDense: true,
                              border: OutlineInputBorder(),
                            ),
                          ),
                          const SizedBox(height: 6),
                          if (groups.isEmpty)
                            const Text(
                              'No recorded decisions yet. Missing telemetry does not mean zero signals.',
                            ),
                          for (final row in groups)
                            if (search.isEmpty ||
                                '${row['stage']} ${row['reason']}'
                                    .toUpperCase()
                                    .contains(search) ||
                                (row['symbols'] as List? ?? const []).any(
                                  (s) => s.toString().toUpperCase().contains(
                                    search,
                                  ),
                                ))
                              ExpansionTile(
                                tilePadding: EdgeInsets.zero,
                                title: Text(
                                  '${row['stage']} | ${row['reason']}',
                                ),
                                subtitle: Text('${row['count']} stocks'),
                                initiallyExpanded: search.isNotEmpty,
                                children: [
                                  Align(
                                    alignment: Alignment.centerLeft,
                                    child: Text(
                                      (row['symbols'] as List? ?? const [])
                                          .where(
                                            (s) =>
                                                search.isEmpty ||
                                                '${row['stage']} ${row['reason']}'
                                                    .toUpperCase()
                                                    .contains(search) ||
                                                s
                                                    .toString()
                                                    .toUpperCase()
                                                    .contains(search),
                                          )
                                          .join(', '),
                                      style: Theme.of(context)
                                          .textTheme
                                          .bodySmall,
                                    ),
                                  ),
                                ],
                              ),
                        ]),
                        _section(
                          context,
                          'Next-session readiness',
                          Icons.checklist,
                          [
                            Text(
                              'Next scheduled session: ${_display(ready['next_session'])}',
                            ),
                            for (final (key, label) in [
                              ('backend', 'Backend responding'),
                              ('configured', 'Local scanner enabled'),
                              ('scheduler_running', 'Scheduler started'),
                              (
                                'scoped_session',
                                'Current organization session',
                              ),
                              ('analyst_ready', 'Eligible research analyst'),
                            ])
                              Row(
                                children: [
                                  Icon(
                                    ready[key] == true
                                        ? Icons.check_circle_outline
                                        : Icons.warning_amber,
                                    size: 18,
                                    color: ready[key] == true
                                        ? Theme.of(context).colorScheme.primary
                                        : Theme.of(context).colorScheme.error,
                                  ),
                                  const SizedBox(width: 8),
                                  Expanded(child: Text(label)),
                                ],
                              ),
                            Text(
                              _display(ready['note']),
                              style: Theme.of(context).textTheme.bodySmall,
                            ),
                          ],
                        ),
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
