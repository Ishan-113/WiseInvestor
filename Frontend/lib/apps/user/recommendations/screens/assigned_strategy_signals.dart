import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../data/api_recommendation_repository.dart';
import 'hybrid_history_card.dart';

/// Tenant-scoped catalog metadata and a distinct, read-only published feed.
/// Metadata alone never grants assignment, execution or analyst-report access.
class AssignedStrategySignals extends StatefulWidget {
  const AssignedStrategySignals({
    super.key,
    required this.repo,
    this.showDetails = false,
    this.v55Builder,
    this.onV55Availability,
  });
  final ApiRecommendationRepository repo;
  final bool showDetails;
  final WidgetBuilder? v55Builder;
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
      if (widget.showDetails ||
          row['available'] != true ||
          definition == null ||
          code == 'v55-long' ||
          (code == 'v55-hybrid' && definition['enabled'] != true))
        return const [];
      return signals.where((signal) {
        final expiry = DateTime.tryParse(signal['expires_at'].toString());
        return signal['strategy'] == code &&
            signal['version'] == definition['version'] &&
            (code != 'v55-hybrid' ||
                (signal['is_private_preview'] == true
                    ? _isValidPrivateHybridPreview(signal)
                    : signal['recommendation_id'] is int)) &&
            (code == 'v55-hybrid' || signal['execution_enabled'] == false) &&
            expiry != null &&
            expiry.isAfter(now);
      }).toList();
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
            )
          else
            _NamedStrategyCard(
              key: ValueKey((strategy['code'], widget.showDetails)),
              strategy: strategy,
              signals: published(strategy),
              showDetails: widget.showDetails,
              onRefresh: refresh,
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
  });
  final Map strategy;
  final List<Map> signals;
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
    // A strategy without an actionable feed still uses the same section rhythm
    // as V55 Long. A published-read-only count is never an executable count.
    if (!widget.showDetails && signals.isEmpty) {
      final available = strategy['available'] == true;
      final hybrid = strategy['code'] == 'v55-hybrid';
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
                  label: const Text('Refresh'),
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
                          available
                              ? (hybrid
                                    ? 'No signals yet'
                                    : 'No published signals')
                              : status,
                          style: theme.textTheme.titleMedium,
                        ),
                        const SizedBox(height: 4),
                        Text(
                          hybrid
                              ? 'Published signals appear here when available.'
                              : available
                              ? 'Waiting for an approved published feed. Signals are read-only.'
                              : 'No published signals available for this workspace or selection.',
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
              title: widget.showDetails
                  ? title
                  : Row(
                      children: [
                        Expanded(child: title),
                        TextButton.icon(
                          onPressed: widget.onRefresh,
                          icon: const Icon(Icons.refresh),
                          label: const Text('Refresh'),
                        ),
                      ],
                    ),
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
                      const Text(
                        'No investor backtest details published for this strategy.',
                      ),
                    ]
                  : [
                      for (final signal in visible) _SignalCard(signal: signal),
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

bool _isValidPrivateHybridPreview(Map signal) {
  final entry = signal['entry'];
  final stop = signal['stop'];
  final target = signal['target'];
  final shares = signal['shares'];
  final symbol = signal['symbol'];
  return signal['strategy'] == 'v55-hybrid' &&
      signal['is_private_preview'] == true &&
      signal['execution_enabled'] == false &&
      signal['recommendation_id'] == null &&
      symbol is String &&
      symbol.isNotEmpty &&
      entry is num &&
      entry.isFinite &&
      stop is num &&
      stop.isFinite &&
      target is num &&
      target.isFinite &&
      0 < stop &&
      stop < entry &&
      entry < target &&
      shares is int &&
      shares > 0 &&
      shares <= 10000;
}

class _SignalCard extends StatelessWidget {
  const _SignalCard({required this.signal});
  final Map signal;
  @override
  Widget build(BuildContext context) {
    final result = signal['result'] is Map ? signal['result'] as Map : const {};
    final best = result['best'] is Map ? result['best'] as Map : const {};
    final expiry = DateTime.tryParse(signal['expires_at'].toString());
    if (expiry == null || !expiry.isAfter(DateTime.now()))
      return const SizedBox.shrink();
    if (signal['strategy'] == 'v55-hybrid') {
      if (signal['is_private_preview'] == true) {
        if (!_isValidPrivateHybridPreview(signal))
          return const SizedBox.shrink();
        String price(String key) => (signal[key] as num).toStringAsFixed(2);
        return ListTile(
          title: Text(signal['symbol'].toString()),
          subtitle: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Text('Private owner preview'),
              Text(
                'Entry ₹${price('entry')} | SL ₹${price('stop')} | TP ₹${price('target')}',
              ),
              Text('Reference quantity: ${signal['shares']}'),
              if (signal['incomplete_coverage'] == true)
                const Text('Incomplete market coverage'),
              const Text('Read-only preview. No order action.'),
            ],
          ),
        );
      }
      return ListTile(
        title: Text(signal['symbol'].toString()),
        subtitle: Text(
          signal['execution_enabled'] == true
              ? 'Kite entry review available in Recommendations'
              : 'Published recommendation · Review in Recommendations',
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
