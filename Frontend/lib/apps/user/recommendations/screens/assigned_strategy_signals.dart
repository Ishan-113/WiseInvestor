import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../data/api_recommendation_repository.dart';
import 'hybrid_history_card.dart';
import 'strategy_card.dart';
import 'strategy_format.dart';

/// Tenant-scoped catalog metadata and a distinct, read-only published feed.
/// Metadata alone never grants assignment, execution or analyst-report access.
class AssignedStrategySignals extends StatefulWidget {
  const AssignedStrategySignals({
    super.key,
    required this.repo,
    this.showDetails = false,
    this.v55Builder,
    this.onV55Availability,
    this.onReviewOrder,
  });
  final ApiRecommendationRepository repo;
  final bool showDetails;
  final WidgetBuilder? v55Builder;
  final ValueChanged<int>? onReviewOrder;
  final void Function(bool signals, bool details)? onV55Availability;

  @override
  State<AssignedStrategySignals> createState() =>
      _AssignedStrategySignalsState();
}

class _AssignedStrategySignalsState extends State<AssignedStrategySignals> {
  Timer? timer;
  List<Map> catalog = [];
  List<Map> strategies = [];
  List<Map> signals = [];
  bool busy = false;
  bool loaded = false;
  bool failed = false;
  late Object _scope;
  int _revision = 0;

  @override
  void initState() {
    super.initState();
    _scope = widget.repo.strategyReadScope;
    widget.repo.addListener(_scopeChanged);
    refresh();
    timer = Timer.periodic(const Duration(seconds: 30), (_) => refresh());
  }

  @override
  void didUpdateWidget(covariant AssignedStrategySignals oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.repo != widget.repo) {
      oldWidget.repo.removeListener(_scopeChanged);
      widget.repo.addListener(_scopeChanged);
      _resetScope();
      refresh();
    }
  }

  void _resetScope() {
    _scope = widget.repo.strategyReadScope;
    _revision++;
    busy = false;
    loaded = false;
    failed = false;
    catalog = [];
    strategies = [];
    signals = [];
  }

  void _scopeChanged() {
    if (!mounted || _scope == widget.repo.strategyReadScope) return;
    setState(_resetScope);
    widget.onV55Availability?.call(false, false);
    refresh();
  }

  @override
  void dispose() {
    timer?.cancel();
    widget.repo.removeListener(_scopeChanged);
    super.dispose();
  }

  Future<void> refresh() async {
    if (busy) return;
    busy = true;
    final revision = ++_revision;
    final repo = widget.repo;
    final scope = repo.strategyReadScope;
    bool current() =>
        mounted &&
        revision == _revision &&
        repo == widget.repo &&
        scope == repo.strategyReadScope;
    try {
      final data = await repo.assignedStrategySignals();
      if (!current()) return;
      // A missing catalog (for example, an older server) cannot imply V55 access.
      if (data['catalog'] is! List)
        throw StateError('Strategy catalog unavailable');
      final codes = <String>{};
      final rows = (data['catalog'] as List)
          .whereType<Map>()
          .where(
            (row) =>
                row['code'] is String &&
                row['name'] is String &&
                (row['code'] as String).isNotEmpty &&
                (row['name'] as String).isNotEmpty &&
                codes.add(row['code'] as String),
          )
          .toList();
      setState(() {
        catalog = rows;
        strategies = (data['strategies'] as List? ?? [])
            .whereType<Map>()
            .toList();
        signals = (data['signals'] as List? ?? []).whereType<Map>().toList();
        loaded = true;
        failed = false;
      });
      widget.onV55Availability?.call(
        rows.any(
          (row) => row['code'] == 'v55-long' && row['available'] == true,
        ),
        rows.any((row) => row['code'] == 'v55-long' && _detailsAvailable(row)),
      );
    } catch (_) {
      if (current()) {
        setState(() {
          catalog = [];
          strategies = [];
          signals = [];
          loaded = true;
          failed = true;
        });
        widget.onV55Availability?.call(false, false);
      }
    } finally {
      if (revision == _revision) busy = false;
    }
  }

  bool _detailsAvailable(Map row) =>
      (row['details_available'] ?? row['available']) == true;

  @override
  Widget build(BuildContext context) {
    if (failed) {
      return TextButton.icon(
        onPressed: refresh,
        icon: const Icon(Icons.refresh),
        label: const Text(
          'Strategy availability unavailable. Refresh to retry.',
        ),
      );
    }
    if (!loaded) return const LinearProgressIndicator();
    if (catalog.isEmpty)
      return const Text('No strategies available in this workspace.');
    final now = DateTime.now();
    final assigned = {
      for (final strategy in strategies)
        if (strategy['enabled'] == true) strategy['code']: strategy,
    };
    List<Map> published(Map row) {
      final code = row['code'];
      final definition = assigned[code];
      if (row['available'] != true || definition == null || code == 'v55-long')
        return const [];
      return signals.where((signal) {
        final expiry = DateTime.tryParse(signal['expires_at'].toString());
        return signal['strategy'] == code &&
            signal['version'] == definition['version'] &&
            (signal['execution_enabled'] == false ||
                (code == 'v55-hybrid' &&
                    signal['execution_enabled'] == true &&
                    signal['live_review_id'] is int &&
                    (signal['live_review_id'] as int) > 0)) &&
            expiry != null &&
            expiry.isAfter(now);
      }).toList();
    }

    // Bind callbacks to the rendered repository scope and generation. An old
    // button can still exist for one frame after a tenant switch or refresh.
    final renderedScope = _scope;
    final renderedRepo = widget.repo;
    final renderedRevision = _revision;
    void reviewOrder(int id) {
      if (!mounted ||
          busy ||
          failed ||
          widget.showDetails ||
          renderedRevision != _revision ||
          renderedRepo != widget.repo ||
          renderedScope != _scope ||
          renderedScope != widget.repo.strategyReadScope) {
        return;
      }
      final hybrid = catalog.where((r) => r['code'] == 'v55-hybrid');
      if (hybrid.isEmpty) return;
      final valid = published(hybrid.first).any((s) {
        final expiry = DateTime.tryParse(s['expires_at'].toString());
        return s['execution_enabled'] == true &&
            s['live_review_id'] == id &&
            expiry != null &&
            expiry.isAfter(DateTime.now());
      });
      if (valid) widget.onReviewOrder?.call(id);
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (final strategy in catalog) ...[
          if (strategy['code'] == 'v55-long' &&
              (widget.showDetails
                  ? _detailsAvailable(strategy)
                  : strategy['available'] == true) &&
              widget.v55Builder != null)
            widget.v55Builder!(context)
          else if (strategy['code'] == 'v55-hybrid' &&
              widget.showDetails &&
              _detailsAvailable(strategy))
            HybridHistoryCard(
              key: ValueKey(('v55-hybrid-history', _scope)),
              repo: widget.repo,
              signals: _TodaySignals(
                strategy: strategy,
                signals: published(strategy),
                onRefresh: refresh,
              ),
            )
          else
            _NamedStrategyCard(
              key: ValueKey((strategy['code'], widget.showDetails)),
              strategy: strategy,
              signals: published(strategy),
              showDetails: widget.showDetails,
              onRefresh: refresh,
              onReviewOrder:
                  busy ||
                      failed ||
                      widget.showDetails ||
                      widget.onReviewOrder == null
                  ? null
                  : reviewOrder,
            ),
          const SizedBox(height: 12),
        ],
      ],
    );
  }
}

class _NamedStrategyCard extends StatefulWidget {
  const _NamedStrategyCard({
    super.key,
    required this.strategy,
    required this.signals,
    required this.showDetails,
    required this.onRefresh,
    this.onReviewOrder,
  });
  final Map strategy;
  final List<Map> signals;
  final ValueChanged<int>? onReviewOrder;
  final bool showDetails;
  final VoidCallback onRefresh;
  @override
  State<_NamedStrategyCard> createState() => _NamedStrategyCardState();
}

class _NamedStrategyCardState extends State<_NamedStrategyCard> {
  static const pageSize = 10;
  int page = 0;
  @override
  Widget build(BuildContext context) {
    final strategy = widget.strategy;
    final signals = widget.signals;
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final subtitle = strategy['subtitle']?.toString() ?? '';
    final status =
        strategy['status']?.toString() ?? 'Not available for execution';
    final title = Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(strategy['name'].toString(), style: theme.textTheme.titleLarge),
        if (widget.showDetails && subtitle.isNotEmpty)
          Text(subtitle, style: theme.textTheme.bodySmall),
        if (!widget.showDetails)
          Text(
            strategy['available'] == true && signals.isEmpty
                ? 'No published signals'
                : status,
            style: theme.textTheme.bodySmall,
          ),
      ],
    );
    // A read-only feed has the same empty-state structure as Long while
    // retaining the actual backend readiness rather than claiming execution.
    if (!widget.showDetails && signals.isEmpty) {
      final available = strategy['available'] == true;
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Wrap(
            alignment: WrapAlignment.spaceBetween,
            crossAxisAlignment: WrapCrossAlignment.center,
            spacing: 12,
            children: [
              Text(
                strategy['name'].toString(),
                style: theme.textTheme.titleLarge,
              ),
              Tooltip(
                message: "Refresh ${strategy['name']} feed",
                child: TextButton.icon(
                  onPressed: widget.onRefresh,
                  icon: const Icon(Icons.refresh),
                  label: const Text('Refresh feed'),
                ),
              ),
            ],
          ),
          Card(
            margin: EdgeInsets.zero,
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Row(
                children: [
                  Container(
                    width: 48,
                    height: 48,
                    decoration: BoxDecoration(
                      color: colors.primary.withAlpha(24),
                      borderRadius: BorderRadius.circular(12),
                    ),
                    child: Icon(Icons.radar, color: colors.primary),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          'No signals yet',
                          style: theme.textTheme.titleMedium,
                        ),
                        const SizedBox(height: 4),
                        Text(
                          available ? 'Published signals appear here.' : status,
                          style: theme.textTheme.bodySmall,
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(width: 8),
                  Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 10,
                      vertical: 6,
                    ),
                    decoration: BoxDecoration(
                      color: colors.surfaceContainerHighest,
                      borderRadius: BorderRadius.circular(6),
                    ),
                    child: Text(
                      '0 published',
                      style: theme.textTheme.labelMedium,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ],
      );
    }
    final canExpand = widget.showDetails || signals.isNotEmpty;
    final pageCount = (signals.length + pageSize - 1) ~/ pageSize;
    final currentPage = pageCount == 0
        ? 0
        : page.clamp(0, pageCount - 1).toInt();
    final visible = signals.skip(currentPage * pageSize).take(pageSize);
    return Card(
      margin: EdgeInsets.zero,
      child: canExpand
          ? ExpansionTile(
              key: ValueKey<String>(
                'strategy:${strategy['code']}:${widget.showDetails}',
              ),
              initiallyExpanded: false,
              title: title,
              childrenPadding: const EdgeInsets.fromLTRB(12, 0, 12, 12),
              expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
              children: widget.showDetails
                  ? [
                      if ((strategy['description']?.toString() ?? '')
                          .isNotEmpty)
                        Text(strategy['description'].toString()),
                      const SizedBox(height: 4),
                      Text(status),
                      if (strategy['available'] == true)
                        const Text(
                          'Current published signals can be viewed on the Signals page.',
                        ),
                      if (strategy['code'] == 'options-radar')
                        _TodaySignals(
                          strategy: strategy,
                          signals: signals,
                          onRefresh: widget.onRefresh,
                        ),
                      const Text(
                        'No investor backtest details published for this strategy.',
                      ),
                    ]
                  : [
                      for (final signal in visible)
                        _SignalCard(
                          signal: signal,
                          onReviewOrder: widget.onReviewOrder,
                        ),
                      if (pageCount > 1)
                        Row(
                          mainAxisAlignment: MainAxisAlignment.end,
                          children: [
                            IconButton(
                              tooltip: 'Previous signal page',
                              onPressed: currentPage > 0
                                  ? () => setState(() => page = currentPage - 1)
                                  : null,
                              icon: const Icon(Icons.chevron_left),
                            ),
                            Text('${currentPage + 1} / $pageCount'),
                            IconButton(
                              tooltip: 'Next signal page',
                              onPressed: currentPage + 1 < pageCount
                                  ? () => setState(() => page = currentPage + 1)
                                  : null,
                              icon: const Icon(Icons.chevron_right),
                            ),
                          ],
                        ),
                    ],
            )
          : Padding(
              padding: const EdgeInsets.all(16),
              child: Row(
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
                  Expanded(child: title),
                ],
              ),
            ),
    );
  }
}

class _TodaySignals extends StatelessWidget {
  const _TodaySignals({
    required this.strategy,
    required this.signals,
    required this.onRefresh,
  });
  final Map strategy;
  final List<Map> signals;
  final VoidCallback onRefresh;
  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final available = strategy['available'] == true;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Wrap(
          alignment: WrapAlignment.spaceBetween,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            Text("Today's signals", style: theme.textTheme.titleMedium),
            TextButton.icon(
              onPressed: onRefresh,
              icon: const Icon(Icons.refresh),
              label: const Text('Refresh'),
            ),
          ],
        ),
        if (signals.isEmpty)
          StrategySignalsEmpty(
            message: available
                ? 'Published signals appear here.'
                : (strategy['status']?.toString() ??
                      'Live signal feed not configured'),
          )
        else ...[
          for (final signal in signals.take(10)) _SignalCard(signal: signal),
          if (signals.length > 10)
            const Text('More signals are available in the Signals tab.'),
        ],
      ],
    );
  }
}

class _SignalCard extends StatelessWidget {
  const _SignalCard({required this.signal, this.onReviewOrder});
  final Map signal;
  final ValueChanged<int>? onReviewOrder;
  @override
  Widget build(BuildContext context) {
    final result = signal['result'] is Map ? signal['result'] as Map : const {};
    final best = result['best'] is Map ? result['best'] as Map : const {};
    final expiry = DateTime.tryParse(signal['expires_at'].toString());
    if (expiry == null || !expiry.isAfter(DateTime.now()))
      return const SizedBox.shrink();
    if (signal['strategy'] == 'v55-hybrid') {
      // This is a published plan, not a fill or an approved brokerage ticket.
      final theme = Theme.of(context);
      Widget level(String label, Object? price, Color color) => Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(label, style: theme.textTheme.labelMedium),
          Text(
            strategyInr(price),
            style: theme.textTheme.titleMedium?.copyWith(color: color),
          ),
        ],
      );
      return Card(
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Wrap(
                alignment: WrapAlignment.spaceBetween,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: [
                  Text(
                    signal['symbol'].toString(),
                    style: theme.textTheme.titleLarge,
                  ),
                  const Chip(label: Text('BUY')),
                ],
              ),
              Text(
                'V55 Hybrid | NSE equity | Intraday',
                style: theme.textTheme.bodySmall,
              ),
              ...signalTerms(signal),
              const Divider(),
              Wrap(
                spacing: 24,
                runSpacing: 12,
                children: [
                  level('Entry', result['entry'], theme.colorScheme.onSurface),
                  level('Stop-loss', result['stop'], theme.colorScheme.error),
                  level(
                    'Target',
                    result['target'],
                    strategyPnlColor(context, 1),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              Text('Analyst-published plan', style: theme.textTheme.labelLarge),
              if (signal['execution_enabled'] == true &&
                  signal['live_review_id'] is int &&
                  (signal['live_review_id'] as int) > 0 &&
                  onReviewOrder != null)
                FilledButton.icon(
                  onPressed: () {
                    if (expiry.isAfter(DateTime.now())) {
                      onReviewOrder!(signal['live_review_id'] as int);
                    }
                  },
                  icon: const Icon(Icons.arrow_forward),
                  label: const Text('Review & place trade'),
                )
              else
                Text(
                  'Broker order review not available.',
                  style: theme.textTheme.bodySmall,
                ),
            ],
          ),
        ),
      );
    }
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              "${signal['symbol']} | ${best['name'] ?? 'Published signal'}",
              style: Theme.of(context).textTheme.titleMedium,
            ),
            Text(
              "Expiry ${result['expiry']} | ${result['confidence']}% rule agreement",
            ),
            const Text(
              'Confidence is not a win probability. Expiry payoff is modeled, not a backtest.',
            ),
            const Divider(),
            Text("Net credit per unit: \u20b9${best['credit']}"),
            Text(
              "Max profit per lot: \u20b9${best['max_profit']}   Max loss: \u20b9${best['max_loss']}",
            ),
            Text(
              "Lot size: ${best['lot_size']}   Breakevens: ${(best['breakevens'] as List? ?? []).join(' / ')}",
            ),
            const SizedBox(height: 8),
            for (final leg in (best['legs'] as List? ?? []).whereType<Map>())
              Text(
                "${leg['side']} ${leg['contract']} | \u20b9${leg['premium']}",
              ),
            const SizedBox(height: 8),
            const Text(
              'Margin and actual execution are not verified. Read-only signal.',
            ),
          ],
        ),
      ),
    );
  }
}
