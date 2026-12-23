import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

typedef PerformanceLoader = Future<Map<String, dynamic>> Function(
  int wallet,
  String from,
  String to,
);

class StrategyPerformanceButton extends StatelessWidget {
  const StrategyPerformanceButton({super.key, required this.load});
  final PerformanceLoader load;
  @override
  Widget build(BuildContext context) => FilledButton.icon(
    icon: const Icon(Icons.analytics_outlined),
    label: const Text('Daily performance'),
    onPressed: () => showDialog<void>(
      context: context,
      builder: (_) => _PerformanceDialog(load: load),
    ),
  );
}

class _PerformanceDialog extends StatefulWidget {
  const _PerformanceDialog({required this.load});
  final PerformanceLoader load;
  @override
  State<_PerformanceDialog> createState() => _PerformanceDialogState();
}

class _PerformanceDialogState extends State<_PerformanceDialog> {
  static const referenceCapital = 100000;
  final from = TextEditingController(), to = TextEditingController();
  String mode = 'backtest';
  late Future<Map<String, dynamic>> current;
  @override
  void initState() {
    super.initState();
    current = widget.load(referenceCapital, '', '');
  }

  @override
  void dispose() {
    from.dispose();
    to.dispose();
    super.dispose();
  }

  void reload() {
    final request = widget.load(
      referenceCapital,
      from.text.trim(),
      to.text.trim(),
    );
    setState(() {
      current = request;
    });
  }

  void clear() {
    from.clear();
    to.clear();
    reload();
  }

  Widget _dateInput(TextEditingController c, String label) => SizedBox(
    width: 146,
    child: TextField(
      controller: c,
      decoration: InputDecoration(
        labelText: label,
        hintText: 'YYYY-MM-DD',
        floatingLabelBehavior: FloatingLabelBehavior.always,
        isDense: true,
        prefixIcon: const Icon(Icons.calendar_today_outlined, size: 16),
        border: const OutlineInputBorder(),
      ),
      onSubmitted: (_) => reload(),
    ),
  );

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    return Dialog(
      insetPadding: const EdgeInsets.all(12),
      backgroundColor: colors.surface,
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 1160),
        child: SizedBox(
          width: double.infinity,
          height: MediaQuery.sizeOf(context).height * .90,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(18, 14, 18, 12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            'Strategy performance',
                            style: theme.textTheme.headlineSmall?.copyWith(
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                          Text(
                            'V55 Long · NSE equity · ₹1,00,000 reference capital',
                            style: theme.textTheme.bodySmall?.copyWith(
                              color: colors.onSurfaceVariant,
                            ),
                          ),
                          const SizedBox(height: 3),
                          Text(
                            'Historical model vs your recorded forward simulations. Not live returns.',
                            style: theme.textTheme.bodySmall?.copyWith(
                              color: colors.onSurfaceVariant,
                            ),
                          ),
                        ],
                      ),
                    ),
                    IconButton(
                      tooltip: 'Close performance',
                      onPressed: () => Navigator.pop(context),
                      icon: const Icon(Icons.close),
                    ),
                  ],
                ),
                const SizedBox(height: 14),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    _dateInput(from, 'From'),
                    _dateInput(to, 'To'),
                    FilledButton.tonalIcon(
                      onPressed: reload,
                      icon: const Icon(Icons.filter_alt_outlined, size: 17),
                      label: const Text('Apply'),
                    ),
                    TextButton(onPressed: clear, child: const Text('Clear')),
                    ChoiceChip(
                      key: const Key('backtest-mode'),
                      label: const Text('Backtest details'),
                      selected: mode == 'backtest',
                      showCheckmark: false,
                      onSelected: (v) {
                        if (v) setState(() => mode = 'backtest');
                      },
                    ),
                    ChoiceChip(
                      key: const Key('forward-mode'),
                      label: const Text('Forward-test details'),
                      selected: mode == 'forward',
                      showCheckmark: false,
                      onSelected: (v) {
                        if (v) setState(() => mode = 'forward');
                      },
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                Expanded(
                  child: FutureBuilder<Map<String, dynamic>>(
                    future: current,
                    builder: (context, snap) {
                      if (snap.connectionState != ConnectionState.done) {
                        return const Center(child: CircularProgressIndicator());
                      }
                      if (snap.hasError || !snap.hasData) {
                        return Center(
                          child: Column(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              const Text(
                                'Performance unavailable. Check the date range or backend.',
                              ),
                              TextButton(
                                onPressed: reload,
                                child: const Text('Retry'),
                              ),
                            ],
                          ),
                        );
                      }
                      final a = Map<String, dynamic>.from(
                        snap.data!['backtest'] as Map,
                      );
                      final b = Map<String, dynamic>.from(
                        snap.data!['forward'] as Map,
                      );
                      final active = mode == 'backtest' ? a : b;
                      final days = (active['days'] as List).cast<Map>();
                      final checks = b['checks'] as Map;
                      final mismatch = checks['mismatched_days'] as List? ?? [];
                      final missing = checks['missing_days'] as List? ?? [];
                      final duplicates = [
                        ...((a['summary'] as Map)['duplicate_trade_ids']
                                as List? ??
                            []),
                        ...((b['summary'] as Map)['duplicate_trade_ids']
                                as List? ??
                            []),
                      ];
                      final alerts = <String>[
                        if (duplicates.isNotEmpty)
                          '${duplicates.length} duplicate records flagged.',
                        if (missing.isNotEmpty)
                          '${missing.length} missing trading sessions.',
                        if (a['summary_mismatch'] == true ||
                            b['summary_mismatch'] == true)
                          'Stored summary differs from trade rows.',
                        if (mismatch.isNotEmpty)
                          'DB / export mismatch: ${mismatch.join(", ")}.',
                        if (a['export_ready'] != true ||
                            b['export_ready'] != true)
                          'An export is not available yet.',
                      ];
                      return ListView.builder(
                        key: const Key('performance-scroll'),
                        itemCount: days.length + 1,
                        itemBuilder: (context, i) {
                          if (i == 0) {
                            return Column(
                              crossAxisAlignment: CrossAxisAlignment.stretch,
                              children: [
                                if (alerts.isNotEmpty)
                                  Container(
                                    padding: const EdgeInsets.all(10),
                                    margin: const EdgeInsets.only(bottom: 10),
                                    decoration: BoxDecoration(
                                      color: colors.errorContainer,
                                      borderRadius: BorderRadius.circular(6),
                                    ),
                                    child: Text(
                                      alerts.join('\n'),
                                      style: TextStyle(
                                        color: colors.onErrorContainer,
                                      ),
                                    ),
                                  ),
                                LayoutBuilder(
                                  builder: (_, box) => box.maxWidth >= 700
                                      ? Row(
                                          crossAxisAlignment:
                                              CrossAxisAlignment.start,
                                          children: [
                                            Expanded(
                                              child: _Metrics(
                                                title: 'Historical backtest',
                                                data: a,
                                                selected: mode == 'backtest',
                                                onTap: () => setState(
                                                  () => mode = 'backtest',
                                                ),
                                              ),
                                            ),
                                            const SizedBox(width: 12),
                                            Expanded(
                                              child: _Metrics(
                                                title: 'Your forward test',
                                                data: b,
                                                selected: mode == 'forward',
                                                onTap: () => setState(
                                                  () => mode = 'forward',
                                                ),
                                              ),
                                            ),
                                          ],
                                        )
                                      : Column(
                                          crossAxisAlignment:
                                              CrossAxisAlignment.stretch,
                                          children: [
                                            _Metrics(
                                              title: 'Historical backtest',
                                              data: a,
                                              selected: mode == 'backtest',
                                              onTap: () => setState(
                                                () => mode = 'backtest',
                                              ),
                                            ),
                                            const SizedBox(height: 8),
                                            _Metrics(
                                              title: 'Your forward test',
                                              data: b,
                                              selected: mode == 'forward',
                                              onTap: () => setState(
                                                () => mode = 'forward',
                                              ),
                                            ),
                                          ],
                                        ),
                                ),
                                const SizedBox(height: 14),
                                _EquityPanel(
                                  summary: active['summary'] as Map,
                                  mode: mode,
                                ),
                                const SizedBox(height: 18),
                                Row(
                                  children: [
                                    Expanded(
                                      child: Text(
                                        'Daily results',
                                        style: theme.textTheme.titleMedium
                                            ?.copyWith(
                                              fontWeight: FontWeight.w700,
                                            ),
                                      ),
                                    ),
                                    Text(
                                      '${days.length} trading days',
                                      style: theme.textTheme.bodySmall
                                          ?.copyWith(
                                            color: colors.onSurfaceVariant,
                                          ),
                                    ),
                                  ],
                                ),
                                const SizedBox(height: 6),
                                if (days.isEmpty)
                                  const Padding(
                                    padding: EdgeInsets.symmetric(vertical: 16),
                                    child: Text(
                                      'No completed trades in this date range.',
                                    ),
                                  ),
                                LayoutBuilder(
                                  builder: (_, box) => box.maxWidth >= 650
                                      ? Container(
                                          padding: const EdgeInsets.symmetric(
                                            horizontal: 16,
                                            vertical: 8,
                                          ),
                                          decoration: BoxDecoration(
                                            color:
                                                colors.surfaceContainerHighest,
                                            borderRadius: BorderRadius.circular(
                                              6,
                                            ),
                                          ),
                                          child: Row(
                                            children: [
                                              for (final h in [
                                                'Date',
                                                'Trades',
                                                'Wins / losses',
                                                'Day P&L',
                                                'Running P&L',
                                              ])
                                                Expanded(
                                                  child: Text(
                                                    h,
                                                    style: theme
                                                        .textTheme
                                                        .labelMedium
                                                        ?.copyWith(
                                                          color: colors
                                                              .onSurfaceVariant,
                                                        ),
                                                  ),
                                                ),
                                            ],
                                          ),
                                        )
                                      : const SizedBox.shrink(),
                                ),
                              ],
                            );
                          }
                          final d = days[days.length - i];
                          return _DayRow(
                            key: PageStorageKey('$mode:${d['date']}'),
                            day: d,
                            mode: mode,
                          );
                        },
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
}

String _n(dynamic value) => value == null
    ? '—'
    : value is num
    ? value.toStringAsFixed(2)
    : value.toString();
String _money(dynamic value, {bool signed = false}) {
  if (value is! num) return '—';
  final parts = value.abs().toStringAsFixed(2).split('.');
  var integer = parts[0];
  String grouped = '';
  if (integer.length > 3) {
    grouped = integer.substring(integer.length - 3);
    integer = integer.substring(0, integer.length - 3);
    while (integer.length > 2) {
      grouped = '${integer.substring(integer.length - 2)},$grouped';
      integer = integer.substring(0, integer.length - 2);
    }
    grouped = '$integer,$grouped';
  } else {
    grouped = integer;
  }
  return '${value < 0
      ? "−"
      : signed && value > 0
      ? "+"
      : ""}₹$grouped.${parts[1]}';
}

String _time(dynamic v) {
  if (v is! String) return '—';
  return v.contains('T') ? v.split('T').last.split('+').first : v;
}

Color _pnlColor(BuildContext c, dynamic value) {
  if (value is! num || value == 0)
    return Theme.of(c).colorScheme.onSurfaceVariant;
  return value < 0
      ? Theme.of(c).colorScheme.error
      : Theme.of(c).brightness == Brightness.dark
      ? const Color(0xff66d9b5)
      : const Color(0xff087a59);
}

class _Metrics extends StatelessWidget {
  const _Metrics({
    required this.title,
    required this.data,
    required this.selected,
    required this.onTap,
  });
  final String title;
  final Map data;
  final bool selected;
  final VoidCallback onTap;
  @override
  Widget build(BuildContext context) {
    final s = data['summary'] as Map;
    final days = (data['days'] as List);
    final theme = Theme.of(context), colors = theme.colorScheme;
    final ready = data['export_ready'] == true;
    final pnl = s['pnl_basis'] == 'net' ? s['net_pnl'] : s['gross_pnl'];
    final wins = (s['wins'] as num? ?? 0).toInt(),
        losses = (s['losses'] as num? ?? 0).toInt(),
        flats = (s['flats'] as num? ?? 0).toInt();
    final range = days.isEmpty
        ? 'No closed trades'
        : '${days.first['date']} – ${days.last['date']}';
    final metrics = <String, String>{
      'Trades': '${s['total_trades']}',
      'Win rate': '${_n(s['win_rate'])}%',
      'Profit factor': _n(s['profit_factor']),
      'Max drawdown': _money(s['max_drawdown']),
    };
    return Material(
      color: colors.surfaceContainerLow,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(10),
        side: BorderSide(
          color: selected ? colors.primary : colors.outlineVariant,
          width: selected ? 1.4 : 1,
        ),
      ),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(14, 12, 14, 8),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            InkWell(
              onTap: onTap,
              borderRadius: BorderRadius.circular(6),
              child: Row(
                children: [
                  Expanded(
                    child: Text(
                      title,
                      style: theme.textTheme.titleMedium?.copyWith(
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                  if (selected)
                    Icon(Icons.check_circle, color: colors.primary, size: 19)
                  else
                    Icon(Icons.chevron_right, color: colors.onSurfaceVariant),
                ],
              ),
            ),
            Text(
              range,
              style: theme.textTheme.bodySmall?.copyWith(
                color: colors.onSurfaceVariant,
              ),
            ),
            const SizedBox(height: 12),
            Text(
              ready ? _money(pnl, signed: true) : 'Not available',
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: theme.textTheme.headlineMedium?.copyWith(
                fontWeight: FontWeight.w800,
                color: _pnlColor(context, pnl),
              ),
            ),
            Text(
              s['pnl_basis'] == 'net'
                  ? 'Net P&L after modeled costs'
                  : 'Gross P&L · costs incomplete',
              style: theme.textTheme.bodySmall?.copyWith(
                color: colors.onSurfaceVariant,
              ),
            ),
            const SizedBox(height: 12),
            LayoutBuilder(
              builder: (_, box) => Wrap(
                spacing: 12,
                runSpacing: 12,
                children: [
                  for (final metric in metrics.entries)
                    SizedBox(
                      width: box.maxWidth >= 430
                          ? (box.maxWidth - 36) / 4
                          : (box.maxWidth - 12) / 2,
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            metric.key,
                            style: theme.textTheme.labelMedium?.copyWith(
                              color: colors.onSurfaceVariant,
                            ),
                          ),
                          const SizedBox(height: 3),
                          Text(
                            ready ? metric.value : '—',
                            style: theme.textTheme.titleMedium?.copyWith(
                              fontWeight: FontWeight.w600,
                            ),
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                          ),
                        ],
                      ),
                    ),
                ],
              ),
            ),
            const SizedBox(height: 10),
            if (wins + losses + flats > 0)
              ClipRRect(
                borderRadius: BorderRadius.circular(3),
                child: SizedBox(
                  height: 5,
                  child: Row(
                    children: [
                      if (wins > 0)
                        Expanded(
                          flex: wins,
                          child: ColoredBox(color: _pnlColor(context, 1)),
                        ),
                      if (losses > 0)
                        Expanded(
                          flex: losses,
                          child: ColoredBox(color: colors.error),
                        ),
                      if (flats > 0)
                        Expanded(
                          flex: flats,
                          child: ColoredBox(color: colors.outline),
                        ),
                    ],
                  ),
                ),
              ),
            const SizedBox(height: 5),
            Row(
              children: [
                Text(
                  '$wins wins',
                  style: theme.textTheme.labelSmall?.copyWith(
                    color: _pnlColor(context, 1),
                  ),
                ),
                const SizedBox(width: 12),
                Text(
                  '$losses losses',
                  style: theme.textTheme.labelSmall?.copyWith(
                    color: colors.error,
                  ),
                ),
                if (flats > 0)
                  Text('  $flats flat', style: theme.textTheme.labelSmall),
              ],
            ),
            ExpansionTile(
              tilePadding: EdgeInsets.zero,
              childrenPadding: const EdgeInsets.only(bottom: 8),
              title: Text(
                'Detailed metrics',
                style: theme.textTheme.labelLarge,
              ),
              children: [
                for (final metric in <String, String>{
                  'Gross P&L': _money(s['gross_pnl']),
                  'Costs': _money(s['charges']),
                  'Entry turnover': _money(s['entry_turnover']),
                  'Return on turnover':
                      '${_n(s['return_on_entry_notional_pct'])}%',
                  'Traded / profitable days':
                      '${s['trading_days'] ?? "—"} / ${s['profitable_days'] ?? "—"}',
                  'Longest losing streak':
                      '${s['longest_losing_streak'] ?? "—"}',
                  'Average win / loss':
                      '${_money(s['avg_win'])} / ${_money(s['avg_loss'])}',
                  'CE / PE': '${s['ce_trades'] ?? 0} / ${s['pe_trades'] ?? 0}',
                }.entries)
                  Padding(
                    padding: const EdgeInsets.symmetric(vertical: 4),
                    child: Row(
                      children: [
                        Expanded(
                          child: Text(
                            metric.key,
                            style: theme.textTheme.bodySmall,
                          ),
                        ),
                        Text(metric.value, style: theme.textTheme.labelMedium),
                      ],
                    ),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _DayRow extends StatelessWidget {
  const _DayRow({super.key, required this.day, required this.mode});
  final Map day;
  final String mode;
  @override
  Widget build(BuildContext context) {
    final s = day['summary'] as Map;
    final trades = (day['trades'] as List).cast<Map>();
    final pnl = s['pnl_basis'] == 'net' ? s['net_pnl'] : s['gross_pnl'];
    final theme = Theme.of(context), colors = theme.colorScheme;
    return Container(
      margin: const EdgeInsets.only(top: 6),
      decoration: BoxDecoration(
        border: Border.all(color: colors.outlineVariant),
        borderRadius: BorderRadius.circular(6),
      ),
      child: ExpansionTile(
        tilePadding: const EdgeInsets.symmetric(horizontal: 12),
        title: LayoutBuilder(
          builder: (_, box) => box.maxWidth >= 610
              ? Row(
                  children: [
                    Expanded(
                      child: Text(
                        '${day['date']}',
                        style: theme.textTheme.titleSmall,
                      ),
                    ),
                    Expanded(child: Text('${s['total_trades']}')),
                    Expanded(child: Text('${s['wins']} W / ${s['losses']} L')),
                    Expanded(
                      child: Text(
                        _money(pnl, signed: true),
                        style: TextStyle(
                          fontWeight: FontWeight.w700,
                          color: _pnlColor(context, pnl),
                        ),
                      ),
                    ),
                    Expanded(
                      child: Text(
                        _money(day['running_total']),
                        style: TextStyle(
                          color: _pnlColor(context, day['running_total']),
                        ),
                      ),
                    ),
                  ],
                )
              : Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Expanded(
                          child: Text(
                            '${day['date']}',
                            style: theme.textTheme.titleSmall,
                          ),
                        ),
                        Text(
                          _money(pnl, signed: true),
                          style: TextStyle(
                            color: _pnlColor(context, pnl),
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ],
                    ),
                    Text(
                      '${s['total_trades']} trades · ${s['wins']} W / ${s['losses']} L · Running ${_money(day['running_total'])}',
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: colors.onSurfaceVariant,
                      ),
                    ),
                  ],
                ),
        ),
        children: [
          LayoutBuilder(
            builder: (_, box) => box.maxWidth >= 650
                ? SingleChildScrollView(
                    key: PageStorageKey('table:$mode:${day['date']}'),
                    scrollDirection: Axis.horizontal,
                    child: DataTable(
                      columnSpacing: 18,
                      columns: [
                        for (final name in [
                          '#',
                          'Entry IST',
                          'Stock',
                          'Side',
                          'Qty',
                          'Entry',
                          'Exit IST',
                          'Exit qty',
                          'Exit (avg)',
                          'SL',
                          'TP',
                          'Final exit',
                          'Partial exits',
                          'Exit reason',
                          'Net P&L',
                          'Group',
                          'Client ID',
                          'Broker',
                          'Strategy',
                          'Source',
                        ])
                          DataColumn(label: Text(name)),
                      ],
                      rows: [
                        for (var j = 0; j < trades.length; j++)
                          DataRow(
                            cells: [
                              DataCell(Text('${j + 1}')),
                              for (final field in [
                                'entry_time',
                                'tradingsymbol',
                                'side',
                                'qty',
                                'entry_price',
                                'exit_time',
                                'exit_qty',
                                'exit_price',
                                'stop',
                                'target',
                                'final_exit_price',
                                'exit_legs',
                                'exit_reason',
                                'net_pnl',
                                'group_service',
                                'client_id',
                                'broker',
                                'strategy',
                                'execution_source',
                              ])
                                DataCell(
                                  Text(
                                    field == 'exit_legs'
                                        ? _partials(trades[j])
                                        : field.endsWith('_time')
                                        ? _time(trades[j][field])
                                        : field == 'net_pnl'
                                        ? _money(trades[j][field], signed: true)
                                        : '${trades[j][field] ?? "—"}',
                                    style: field == 'net_pnl'
                                        ? TextStyle(
                                            color: _pnlColor(
                                              context,
                                              trades[j][field],
                                            ),
                                            fontWeight: FontWeight.w600,
                                          )
                                        : null,
                                  ),
                                ),
                            ],
                          ),
                      ],
                    ),
                  )
                : Column(
                    children: [for (final row in trades) _Trade(row: row)],
                  ),
          ),
        ],
      ),
    );
  }
}

String _partials(Map row) {
  final legs = (row['exit_legs'] as List? ?? []).whereType<Map>().toList();
  if (legs.length < 2) return '-';
  return legs
      .take(legs.length - 1)
      .map(
        (leg) =>
            "${leg['qty']} @ ${_money(leg['price'])} (${_time(leg['time'])})",
      )
      .join(', ');
}

class _Trade extends StatelessWidget {
  const _Trade({required this.row});
  final Map row;
  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.fromLTRB(12, 8, 12, 12),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            Expanded(
              child: Text(
                '${row['tradingsymbol']} · ${row['side']}',
                style: Theme.of(context).textTheme.titleSmall,
              ),
            ),
            Text(
              _money(row['net_pnl'], signed: true),
              style: TextStyle(
                fontWeight: FontWeight.w700,
                color: _pnlColor(context, row['net_pnl']),
              ),
            ),
          ],
        ),
        Text(
          '${_time(row['entry_time'])} → ${_time(row['exit_time'])} IST · Qty ${row['qty']}',
        ),
        Text(
          'Entry ${_money(row['entry_price'])} · Exit ${_money(row['exit_price'])} · Exit qty ${row['exit_qty']}',
        ),
        Text(
          'Gross ${_money(row['gross_pnl'])} · Costs ${_money(row['charges'])}',
          style: Theme.of(context).textTheme.bodySmall,
        ),
        Text(
          'Group ${row['group_service'] ?? "—"} · Client ${row['client_id'] ?? "—"} · Broker ${row['broker'] ?? "—"} · ${row['strategy']} · ${row['execution_source']}',
          style: Theme.of(context).textTheme.bodySmall,
        ),
        Text(
          'SL ${_money(row['stop'])} | TP ${_money(row['target'])} | Final exit ${_money(row['final_exit_price'])}',
          style: Theme.of(context).textTheme.bodySmall,
        ),
        Text(
          "Partial exits: ${_partials(row)} | ${row['exit_reason'] ?? '-'}",
          style: Theme.of(context).textTheme.bodySmall,
        ),
        const Divider(),
      ],
    ),
  );
}

class _EquityPanel extends StatelessWidget {
  const _EquityPanel({required this.summary, required this.mode});
  final Map summary;
  final String mode;
  @override
  Widget build(BuildContext context) {
    final series = (summary['equity_curve'] as List? ?? []).cast<Map>();
    final theme = Theme.of(context), colors = theme.colorScheme;
    final lineColor = Theme.of(context).brightness == Brightness.dark
        ? const Color(0xff65d9b5)
        : const Color(0xff087a59);
    return Container(
      decoration: BoxDecoration(
        color: colors.surfaceContainerLow,
        border: Border.all(color: colors.outlineVariant),
        borderRadius: BorderRadius.circular(10),
      ),
      padding: const EdgeInsets.all(14),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'Equity growth',
                      style: theme.textTheme.titleMedium?.copyWith(
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                    Text(
                      '${mode == "backtest" ? "Historical" : "Forward"} · cumulative ${summary["pnl_basis"]} P&L',
                      style: theme.textTheme.labelMedium?.copyWith(
                        color: colors.onSurfaceVariant,
                      ),
                    ),
                  ],
                ),
              ),
              Text(
                _money(
                  summary['pnl_basis'] == 'net'
                      ? summary['net_pnl']
                      : summary['gross_pnl'],
                  signed: true,
                ),
                style: theme.textTheme.titleLarge?.copyWith(
                  color: _pnlColor(
                    context,
                    summary['pnl_basis'] == 'net'
                        ? summary['net_pnl']
                        : summary['gross_pnl'],
                  ),
                  fontWeight: FontWeight.w700,
                ),
              ),
            ],
          ),
          const SizedBox(height: 14),
          if (series.isEmpty)
            const SizedBox(
              height: 130,
              child: Center(child: Text('No equity history for this range.')),
            )
          else
            LayoutBuilder(
              builder: (_, box) => SizedBox(
                height: box.maxWidth < 500 ? 170 : 230,
                width: double.infinity,
                child: CustomPaint(
                  key: const Key('performance-equity-curve'),
                  painter: _EquityPainter(
                    series,
                    lineColor,
                    colors.outlineVariant,
                    colors.onSurfaceVariant,
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }
}

class _EquityPainter extends CustomPainter {
  const _EquityPainter(this.points, this.accent, this.grid, this.ink);
  final List<Map> points;
  final Color accent, grid, ink;
  @override
  void paint(Canvas c, Size size) {
    if (points.isEmpty) return;
    final rect = Rect.fromLTRB(5, 7, size.width - 56, size.height - 23);
    if (rect.width <= 0 || rect.height <= 0) return;
    final values = points
        .map((r) => (r['cumulative_pnl'] as num).toDouble())
        .toList();
    final low = math.min(0.0, values.reduce(math.min)),
        high = math.max(0.0, values.reduce(math.max));
    final pad = math.max((high - low) * .08, 1.0);
    final lo = low - pad, hi = high + pad;
    double y(double v) => rect.bottom - (v - lo) / (hi - lo) * rect.height;
    final dates = points
        .map((p) => DateTime.parse(p['date'] as String))
        .toList();
    final first = dates.first, last = dates.last;
    final span = math.max(1, last.difference(first).inDays + 1);
    double x(int i) =>
        rect.left + (dates[i].difference(first).inDays + 1) / span * rect.width;
    String compact(double n) => n.abs() >= 100000
        ? '${(n / 100000).toStringAsFixed(1)}L'
        : n.abs() >= 1000
        ? '${(n / 1000).toStringAsFixed(1)}k'
        : n.toStringAsFixed(0);
    void label(String v, double x, double y) {
      final p = TextPainter(
        text: TextSpan(
          text: v,
          style: TextStyle(color: ink, fontSize: 10),
        ),
        textDirection: TextDirection.ltr,
      )..layout();
      p.paint(c, Offset(x, y));
      p.dispose();
    }

    for (var i = 0; i <= 4; i++) {
      final v = lo + (hi - lo) * i / 4;
      c.drawLine(
        Offset(rect.left, y(v)),
        Offset(rect.right, y(v)),
        Paint()
          ..color = grid.withAlpha(130)
          ..strokeWidth = .7,
      );
      label(compact(v), rect.right + 5, y(v) - 6);
    }
    c.drawLine(
      Offset(rect.left, y(0)),
      Offset(rect.right, y(0)),
      Paint()
        ..color = grid
        ..strokeWidth = 1,
    );
    final line = Path()..moveTo(rect.left, y(0));
    for (var i = 0; i < values.length; i++) {
      line.lineTo(x(i), y(values[i]));
    }
    final fill = Path.from(line)
      ..lineTo(rect.right, rect.bottom)
      ..lineTo(rect.left, rect.bottom)
      ..close();
    c.save();
    c.clipRect(rect.inflate(1));
    c.drawPath(
      fill,
      Paint()
        ..shader = LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          colors: [accent.withAlpha(78), accent.withAlpha(0)],
        ).createShader(rect),
    );
    c.drawPath(
      line,
      Paint()
        ..color = accent
        ..strokeWidth = 2.2
        ..strokeJoin = StrokeJoin.round
        ..style = PaintingStyle.stroke,
    );
    c.drawCircle(
      Offset(x(values.length - 1), y(values.last)),
      3.2,
      Paint()..color = accent,
    );
    c.restore();
    label(
      '${first.year}-${first.month.toString().padLeft(2, "0")}',
      rect.left,
      rect.bottom + 7,
    );
    if (first != last)
      label(
        '${last.year}-${last.month.toString().padLeft(2, "0")}',
        math.max(rect.left, rect.right - 42),
        rect.bottom + 7,
      );
  }

  @override
  bool shouldRepaint(covariant _EquityPainter old) =>
      old.points != points ||
      old.accent != accent ||
      old.grid != grid ||
      old.ink != ink;
}
