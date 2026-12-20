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
  int _revision = 0;

  @override
  void initState() {
    super.initState();
    refresh();
    timer = Timer.periodic(const Duration(seconds: 15), (_) {
      final now = DateTime.now().toUtc().add(
        const Duration(hours: 5, minutes: 30),
      );
      if (now.hour == 9 && now.minute >= 30 && now.minute <= 41 && !placing) {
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
        });
      }
    } catch (_) {
      if (mounted && revision == _revision) {
        setState(() {
          failed = true;
          calls = [];
        });
      }
    } finally {
      if (revision == _revision) loading = false;
    }
  }

  Future<void> place(int id) async {
    if (placing) return;
    // Discard any background response started before the placement.
    _revision++;
    loading = false;
    setState(() => placing = true);
    try {
      await widget.repo.placePaper(id);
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
      return TextButton(
        onPressed: refresh,
        child: const Text('Paper feed unavailable · Retry'),
      );
    }
    if (calls.isEmpty) return const SizedBox.shrink();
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
                    if (c['fill'] != null)
                      Text('Paper trade placed · ${c["fill"]}')
                    else if (c['active'] == true) ...[
                      const Text(
                        'Enter before 9:40 AM IST. Price must be in range.',
                      ),
                      FilledButton(
                        onPressed: placing ? null : () => place(c['id'] as int),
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
