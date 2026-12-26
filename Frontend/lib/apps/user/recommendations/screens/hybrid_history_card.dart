import 'package:material_ui/material_ui.dart';

import '../data/api_recommendation_repository.dart';
import 'strategy_card.dart';
import 'strategy_format.dart';
import 'strategy_performance.dart' show performanceDate;
import 'v55_equity_curve.dart';
import 'trade_record_card.dart';

/// Historical evidence only. It never grants assignment or execution rights.
class HybridHistoryCard extends StatefulWidget {
  const HybridHistoryCard({
    super.key,
    required this.repo,
    required this.signals,
  });
  final ApiRecommendationRepository repo;
  final Widget signals;

  @override
  State<HybridHistoryCard> createState() => _HybridHistoryCardState();
}

class _HybridHistoryCardState extends State<HybridHistoryCard> {
  Future<Map<String, dynamic>>? archive;

  Future<Map<String, dynamic>> _load() async {
    final scope = widget.repo.strategyReadScope;
    final data = await widget.repo.hybridHistory('summary');
    if (scope != widget.repo.strategyReadScope ||
        data['strategy'] != 'v55-hybrid' ||
        data['kind'] != 'summary' ||
        data['summary'] is! Map) {
      throw const FormatException('Invalid Hybrid archive response');
    }
    final h = Map<String, dynamic>.from(data['summary'] as Map);
    bool number(Object? v) => v is num && v.isFinite;
    final points = h['equity_points'];
    if ([
          'capital',
          'net',
          'win_rate',
          'drawdown',
          'fees',
        ].any((k) => !number(h[k])) ||
        [
          'trades',
          'days',
          'wins',
          'losses',
          'archive_sessions',
        ].any((k) => h[k] is! int) ||
        [
          'start',
          'end',
          'report_version',
          'cost_model',
          'limitations',
        ].any((k) => h[k] is! String) ||
        points is! List ||
        points.any(
          (r) => r is! List || r.length < 2 || !number(r[0]) || !number(r[1]),
        )) {
      throw const FormatException('Invalid Hybrid report');
    }
    return h;
  }

  void _open(String kind, Map<String, dynamic> summary) => showDialog<void>(
    context: context,
    builder: (_) =>
        _HybridHistoryDialog(repo: widget.repo, kind: kind, summary: summary),
  );

  @override
  Widget build(BuildContext context) => StrategyCard(
    title: 'V55 Hybrid',
    subtitle: 'NSE cash equity / Intraday',
    onExpansionChanged: (expanded) {
      if (expanded && archive == null) {
        setState(() {
          archive = _load();
        });
      }
    },
    signals: widget.signals,
    evidenceOverride: FutureBuilder<Map<String, dynamic>>(
      future: archive,
      builder: (context, snap) {
        if (snap.connectionState != ConnectionState.done) {
          return const _HistoryStatus(loading: true);
        }
        if (snap.hasError || !snap.hasData) {
          return _HistoryStatus(
            loading: false,
            retry: () => setState(() {
              archive = _load();
            }),
          );
        }
        final h = snap.data!;
        return StrategyBacktest(
          variant: 'V55 Hybrid',
          period: "${h['start']} - ${h['end']}",
          net: h['net'] as num,
          winRate: "${(h['win_rate'] as num).toStringAsFixed(2)}%",
          trades: h['trades'].toString(),
          drawdown: strategyInr(h['drawdown']),
          chart: V55EquityCurve(
            points: (h['equity_points'] as List)
                .map((r) => ((r[0] as num).toInt(), (r[1] as num).toInt()))
                .toList(),
            start: h['start'] as String,
          ),
          ledger: Wrap(
            spacing: 8,
            runSpacing: 6,
            children: [
              FilledButton.icon(
                onPressed: () => _open('days', h),
                icon: const Icon(Icons.analytics_outlined),
                label: const Text('Daily performance'),
              ),
              OutlinedButton.icon(
                onPressed: () => _open('trades', h),
                icon: const Icon(Icons.history),
                label: const Text('Daily trade records'),
              ),
            ],
          ),
          methodologyNote: 'Historical simulation only. Not live returns.',
          details: BacktestBreakdown(
            wins: h['wins'] as int,
            losses: h['losses'] as int,
            tradedSessions: h['days'] as int,
            archiveSessions: h['archive_sessions'] as int,
            startingCapital: strategyInr(h['capital'], decimals: 0),
            modeledCost: h['cost_model'] as String,
            costLabel: 'Modeled charges and slippage',
            reportVersion: h['report_version'] as String,
            caveat: h['limitations'] as String,
          ),
        );
      },
    ),
  );
}

class _HistoryStatus extends StatelessWidget {
  const _HistoryStatus({required this.loading, this.retry});
  final bool loading;
  final VoidCallback? retry;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return Container(
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        border: Border.all(color: colors.outlineVariant),
        borderRadius: BorderRadius.circular(12),
        color: colors.surfaceContainerLow,
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (loading)
                const SizedBox(
                  width: 24,
                  height: 24,
                  child: CircularProgressIndicator(strokeWidth: 2),
                )
              else
                Icon(Icons.warning_amber_outlined, color: colors.error),
              const SizedBox(width: 12),
              Expanded(
                child: Text(
                  loading
                      ? 'Loading Hybrid historical backtest…'
                      : 'Verified Hybrid historical evidence unavailable.',
                ),
              ),
            ],
          ),
          if (retry != null)
            TextButton(onPressed: retry, child: const Text('Retry')),
        ],
      ),
    );
  }
}

class _HybridHistoryDialog extends StatefulWidget {
  const _HybridHistoryDialog({
    required this.repo,
    required this.kind,
    required this.summary,
  });
  final Map<String, dynamic> summary;
  final ApiRecommendationRepository repo;
  final String kind;

  @override
  State<_HybridHistoryDialog> createState() => _HybridHistoryDialogState();
}

class _HybridHistoryDialogState extends State<_HybridHistoryDialog> {
  late final Object scope;
  late Future<Map<String, dynamic>> data;
  final searchController = TextEditingController();
  int page = 1;
  String search = '';
  bool scopeChanged = false;
  bool get daily => widget.kind == 'days';

  @override
  void initState() {
    super.initState();
    scope = widget.repo.strategyReadScope;
    widget.repo.addListener(_checkScope);
    data = _load();
  }

  void _checkScope() {
    if (mounted && scope != widget.repo.strategyReadScope) {
      setState(() => scopeChanged = true);
    }
  }

  @override
  void dispose() {
    widget.repo.removeListener(_checkScope);
    searchController.dispose();
    super.dispose();
  }

  Future<Map<String, dynamic>> _load() async {
    final result = await widget.repo.hybridHistory(
      widget.kind,
      page: page,
      search: search,
    );
    if (scope != widget.repo.strategyReadScope ||
        result['strategy'] != 'v55-hybrid' ||
        result['kind'] != widget.kind ||
        result['rows'] is! List ||
        result['pagination'] is! Map) {
      throw const FormatException('Invalid Hybrid history response');
    }
    final p = result['pagination'] as Map;
    final rows = result['rows'] as List;
    bool number(Object? v) => v is num && v.isFinite;
    bool positiveInteger(Object? v) => v is int && v > 0;
    bool nonnegativeInteger(Object? v) => v is int && v >= 0;
    final currentPage = p['page'];
    final totalPages = p['pages'];
    if (!positiveInteger(currentPage) ||
        !positiveInteger(totalPages) ||
        (currentPage as int) > (totalPages as int) ||
        !nonnegativeInteger(p['count']) ||
        rows.length > 20 ||
        rows.any(
          (r) =>
              r is! Map ||
              r['date'] is! String ||
              !number(r['net']) ||
              (daily
                  ? (r['trade_rows'] != null &&
                            (r['trade_rows'] is! List ||
                                (r['trade_rows'] as List).any(
                                  (trade) =>
                                      trade is! Map ||
                                      trade['ticker'] is! String ||
                                      trade['arm'] is! String ||
                                      !number(trade['net']),
                                ))) ||
                        !number(r['running_net']) ||
                        [
                          'trades',
                          'wins',
                          'losses',
                        ].any((k) => !nonnegativeInteger(r[k]))
                  : [
                          'ticker',
                          'arm',
                          'entry_time',
                          'exit_time',
                          'reason',
                        ].any((k) => r[k] is! String) ||
                        !positiveInteger(r['shares']) ||
                        [
                          'entry',
                          'stop',
                          'target',
                          'fees',
                        ].any((k) => !number(r[k]))),
        )) {
      throw const FormatException('Invalid Hybrid history page');
    }
    return result;
  }

  void _refresh(int next) {
    if (scopeChanged || scope != widget.repo.strategyReadScope) return;
    setState(() {
      page = next;
      data = _load();
    });
  }

  Widget _trade(Map row) => TradeRecordCard(
    heading: '${row['ticker']}',
    caption: '${performanceDate(row['date'])} · ${row['arm']}',
    net: row['net'],
    fields: [
      ('Entry', "${row['entry_time']} IST @ ${strategyInr(row['entry'])}"),
      ('Exit', "${row['exit_time']} IST"),
      ('Quantity', '${row['shares']}'),
      ('Exit reason', '${row['reason']}'),
    ],
    details: [
      ('Exit price', 'Not recorded'),
      ('Stop loss', strategyInr(row['stop'])),
      ('Take profit', strategyInr(row['target'])),
      ('Fees', strategyInr(row['fees'])),
    ],
  );

  Widget _dayFields(Map row) => LayoutBuilder(
    builder: (context, box) {
      final theme = Theme.of(context);
      final pnl = Text(
        strategyInr(row['net'], signed: true),
        style: theme.textTheme.bodyMedium?.copyWith(
          fontWeight: FontWeight.w700,
          color: strategyPnlColor(context, row['net']),
        ),
      );
      final running = Text(
        strategyInr(row['running_net'], signed: true),
        style: theme.textTheme.bodyMedium?.copyWith(
          color: strategyPnlColor(context, row['running_net']),
        ),
      );
      return box.maxWidth >= 610
          ? Row(
              children: [
                Expanded(
                  child: Text(
                    performanceDate(row['date']),
                    style: theme.textTheme.titleSmall,
                  ),
                ),
                Expanded(child: Text('${row['trades']}')),
                Expanded(child: Text("${row['wins']} W / ${row['losses']} L")),
                Expanded(child: pnl),
                Expanded(child: running),
              ],
            )
          : Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Text(
                        performanceDate(row['date']),
                        style: theme.textTheme.titleSmall,
                      ),
                    ),
                    pnl,
                  ],
                ),
                Text(
                  "${row['trades']} trades · ${row['wins']} W / ${row['losses']} L",
                  style: theme.textTheme.bodySmall,
                ),
                running,
              ],
            );
    },
  );
  Widget _row(Map row) => daily
      ? Card(
          margin: const EdgeInsets.only(bottom: 6),
          child: ExpansionTile(
            tilePadding: const EdgeInsets.symmetric(horizontal: 12),
            title: _dayFields(row),
            children: [
              for (final trade
                  in (row['trade_rows'] as List? ?? const []).whereType<Map>())
                _trade(trade),
              if ((row['trade_rows'] as List? ?? const []).isEmpty)
                const Padding(
                  padding: EdgeInsets.all(12),
                  child: Text('Trade detail unavailable.'),
                ),
            ],
          ),
        )
      : _trade(row);

  Widget _overview(BuildContext context) {
    final h = widget.summary,
        theme = Theme.of(context),
        colors = theme.colorScheme;
    final metrics = [
      ('Trades', '${h['trades']}'),
      ('Win rate', "${(h['win_rate'] as num).toStringAsFixed(2)}%"),
      ('Traded days', '${h['days']}'),
      ('Max drawdown', strategyInr(h['drawdown'])),
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Card(
          color: colors.surfaceContainerLow,
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text(
                  'Historical backtest · full archive',
                  style: theme.textTheme.titleMedium,
                ),
                Text(
                  "${h['start']} – ${h['end']}",
                  style: theme.textTheme.bodySmall,
                ),
                const SizedBox(height: 8),
                Text(
                  strategyInr(h['net'], signed: true),
                  style: theme.textTheme.headlineMedium?.copyWith(
                    color: strategyPnlColor(context, h['net']),
                    fontWeight: FontWeight.w800,
                  ),
                ),
                Text(
                  'Net P&L after modeled costs',
                  style: theme.textTheme.bodySmall,
                ),
                const SizedBox(height: 10),
                LayoutBuilder(
                  builder: (_, box) {
                    final cols = box.maxWidth >= 440 ? 4 : 2;
                    return Wrap(
                      spacing: 12,
                      runSpacing: 12,
                      children: [
                        for (final m in metrics)
                          SizedBox(
                            width: (box.maxWidth - (cols - 1) * 12) / cols,
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(m.$1, style: theme.textTheme.labelMedium),
                                Text(m.$2, style: theme.textTheme.titleMedium),
                              ],
                            ),
                          ),
                      ],
                    );
                  },
                ),
                const SizedBox(height: 8),
                Text(
                  "${h['wins']} wins · ${h['losses']} losses",
                  style: theme.textTheme.bodySmall,
                ),
                Text(
                  'Forward performance unavailable',
                  style: theme.textTheme.labelMedium,
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 8),
        Card(
          color: colors.surfaceContainerLow,
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text('Equity growth', style: theme.textTheme.titleMedium),
                const Text('Historical account equity (INR)'),
                V55EquityCurve(
                  points: (h['equity_points'] as List)
                      .map(
                        (r) => ((r[0] as num).toInt(), (r[1] as num).toInt()),
                      )
                      .toList(),
                  start: h['start'] as String,
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),
        Text('Daily results', style: theme.textTheme.titleMedium),
        const SizedBox(height: 6),
        LayoutBuilder(
          builder: (_, box) => box.maxWidth >= 650
              ? Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 12,
                    vertical: 8,
                  ),
                  decoration: BoxDecoration(
                    color: colors.surfaceContainerHighest,
                    borderRadius: BorderRadius.circular(6),
                  ),
                  child: Row(
                    children: [
                      for (final label in [
                        'Date',
                        'Trades',
                        'Wins / losses',
                        'Day P&L',
                        'Running P&L',
                      ])
                        Expanded(
                          child: Text(
                            label,
                            style: theme.textTheme.labelMedium,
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

  @override
  Widget build(BuildContext context) => Dialog(
    insetPadding: const EdgeInsets.all(12),
    child: ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 1160),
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
                      daily
                          ? 'Strategy performance — V55 Hybrid'
                          : 'V55 Hybrid · Daily trade records',
                      style: Theme.of(context).textTheme.titleLarge,
                    ),
                  ),
                  IconButton(
                    tooltip: 'Close Hybrid records',
                    icon: const Icon(Icons.close),
                    onPressed: () => Navigator.pop(context),
                  ),
                ],
              ),
              const Text(
                'Historical simulation · ₹1,00,000 reference · not live returns.',
              ),
              const SizedBox(height: 8),
              if (!scopeChanged && scope == widget.repo.strategyReadScope) ...[
                TextField(
                  controller: searchController,
                  decoration: InputDecoration(
                    labelText: daily
                        ? 'Filter by date (YYYY-MM-DD)'
                        : 'Filter by date or symbol',
                    suffixIcon: IconButton(
                      icon: const Icon(Icons.search),
                      tooltip: 'Search Hybrid history',
                      onPressed: () {
                        search = searchController.text.trim();
                        _refresh(1);
                      },
                    ),
                  ),
                  onSubmitted: (v) {
                    search = v.trim();
                    _refresh(1);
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
                        return Center(
                          child: _HistoryStatus(
                            loading: false,
                            retry: () => _refresh(page),
                          ),
                        );
                      }
                      final result = snap.data!;
                      final p = result['pagination'] as Map;
                      final pages = p['pages'] as int? ?? 1;
                      final current = p['page'] as int? ?? 1;
                      final rows = (result['rows'] as List)
                          .whereType<Map>()
                          .toList();
                      return Column(
                        children: [
                          Row(
                            mainAxisAlignment: MainAxisAlignment.center,
                            children: [
                              IconButton(
                                tooltip: 'Previous Hybrid page',
                                icon: const Icon(Icons.chevron_left),
                                onPressed: current > 1
                                    ? () => _refresh(current - 1)
                                    : null,
                              ),
                              Text('Page $current of $pages'),
                              IconButton(
                                tooltip: 'Next Hybrid page',
                                icon: const Icon(Icons.chevron_right),
                                onPressed: current < pages
                                    ? () => _refresh(current + 1)
                                    : null,
                              ),
                            ],
                          ),
                          Expanded(
                            child: rows.isEmpty
                                ? const Center(
                                    child: Text('No modeled records match.'),
                                  )
                                : ListView.builder(
                                    key: const Key("hybrid-history-scroll"),
                                    itemCount: rows.length + (daily ? 1 : 0),
                                    itemBuilder: (_, i) => daily && i == 0
                                        ? _overview(context)
                                        : _row(rows[i - (daily ? 1 : 0)]),
                                  ),
                          ),
                        ],
                      );
                    },
                  ),
                ),
              ] else
                const Text('Workspace changed. Close and reopen the report.'),
            ],
          ),
        ),
      ),
    ),
  );
}
