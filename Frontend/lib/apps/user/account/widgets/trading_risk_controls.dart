import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../../../../core/network/api_client.dart';

/// The server is authoritative; this display never enables or submits orders.
class TradingRiskControls extends StatefulWidget {
  const TradingRiskControls({
    super.key,
    required this.apiClient,
    this.organizationId,
    this.showControls = false,
  });
  final ApiClient apiClient;
  final int? organizationId;
  final bool showControls;

  @override
  State<TradingRiskControls> createState() => _TradingRiskControlsState();
}

class _TradingRiskControlsState extends State<TradingRiskControls> {
  Map? status;
  bool busy = false, unavailable = false;
  Timer? timer;
  static const endpoint = 'organizations/risk-controls/';
  Map<String, String>? get headers => widget.organizationId == null
      ? null
      : {'X-Organization-ID': '${widget.organizationId}'};

  @override
  void initState() {
    super.initState();
    refresh();
    timer = Timer.periodic(const Duration(seconds: 20), (_) => refresh());
  }

  @override
  void dispose() {
    timer?.cancel();
    super.dispose();
  }

  Future<void> refresh() async {
    if (busy) return;
    busy = true;
    try {
      final result = await widget.apiClient.get(endpoint, headers: headers);
      if (mounted)
        setState(() {
          status = result as Map;
          unavailable = false;
        });
    } catch (_) {
      if (mounted) setState(() => unavailable = true);
    } finally {
      busy = false;
    }
  }

  Future<void> updatePause() async {
    if (busy || unavailable || status == null) return;
    final resume = status!['self_paused'] == true;
    final action = resume ? 'resume' : 'pause';
    var reasonDraft = '';
    final reason = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(resume ? 'Resume my entries?' : 'Pause my new entries?'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(
              resume
                  ? 'Only your personal pause will be removed. Admin and platform pauses still apply.'
                  : 'Blocks new entries across your WiseInvestor account. Existing orders and positions remain unchanged.',
            ),
            const SizedBox(height: 12),
            TextField(
              onChanged: (value) => reasonDraft = value,
              maxLength: 240,
              decoration: const InputDecoration(labelText: 'Reason (required)'),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () {
              final value = reasonDraft.trim();
              if (value.isNotEmpty) Navigator.pop(ctx, value);
            },
            child: Text(resume ? 'Confirm resume' : 'Confirm pause'),
          ),
        ],
      ),
    );
    if (reason == null || !mounted) return;
    setState(() => busy = true);
    try {
      final result = await widget.apiClient.post(
        endpoint,
        headers: headers,
        body: {
          'action': action,
          'confirmation': action.toUpperCase(),
          'reason': reason,
        },
      );
      if (mounted)
        setState(() {
          status = result as Map;
          unavailable = false;
        });
    } catch (_) {
      if (mounted) {
        setState(() => unavailable = true);
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text('Change not confirmed. Refresh risk status.'),
          ),
        );
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final flags = [
      if (status?['platform_paused'] == true) 'Platform',
      if (status?['organization_paused'] == true) 'Organization',
      if (status?['admin_paused'] == true) 'Administrator',
      if (status?['self_paused'] == true) 'Personal',
      if (status?['v55_paused'] == true) 'V55 Long',
    ];
    if (!widget.showControls && flags.isEmpty) return const SizedBox.shrink();
    final theme = Theme.of(context);
    final paused = flags.isNotEmpty;
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      color: paused
          ? theme.colorScheme.errorContainer
          : theme.colorScheme.surfaceContainerLow,
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(
              paused
                  ? 'New entries paused: ${flags.join(', ')}'
                  : 'Trading Risk Controls',
              style: theme.textTheme.titleMedium?.copyWith(
                color: paused
                    ? theme.colorScheme.onErrorContainer
                    : theme.colorScheme.onSurface,
              ),
            ),
            const SizedBox(height: 4),
            Text(
              paused
                  ? 'Manage existing positions or cancel pending orders in your broker. No automatic liquidation.'
                  : 'Pause new entries for your own account. Other restrictions remain independent.',
            ),
            if (unavailable)
              const Text(
                'Risk status unavailable; refresh before changing the switch.',
              ),
            if (widget.showControls)
              Wrap(
                spacing: 8,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: [
                  OutlinedButton.icon(
                    onPressed: busy || unavailable || status == null
                        ? null
                        : updatePause,
                    icon: Icon(
                      status?['self_paused'] == true
                          ? Icons.play_arrow
                          : Icons.pause_circle_outline,
                    ),
                    label: Text(
                      status?['self_paused'] == true
                          ? 'Resume my entries'
                          : 'Pause my entries',
                    ),
                  ),
                  TextButton(
                    onPressed: busy ? null : refresh,
                    child: const Text('Refresh status'),
                  ),
                ],
              ),
          ],
        ),
      ),
    );
  }
}
