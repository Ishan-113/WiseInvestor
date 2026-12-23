import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'privacy_value.dart';

import '../../../../core/authentication/auth_service.dart';
import '../../../../core/network/api_client.dart';
import '../../../../core/organizations/organization_context_controller.dart';
import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_spacing.dart';

/// Shows only the current investor's public execution IP for the active org.
class ExecutionIpSection extends StatelessWidget {
  const ExecutionIpSection({
    super.key,
    required this.apiClient,
    required this.authService,
    required this.organizationContext,
  });

  final ApiClient apiClient;
  final AuthService authService;
  final OrganizationContextController organizationContext;

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: Listenable.merge([authService, organizationContext]),
      builder: (context, _) {
        final session = authService.session;
        if (!session.isAuthenticated) return const SizedBox.shrink();

        final slug = organizationContext.selectedSlug;
        final user = session.user;
        final organizations = user?['organizations'];
        final isMember =
            slug != null &&
            organizations is List &&
            organizations.any(
              (entry) => entry is Map && entry['organization_slug'] == slug,
            );

        if (!isMember || slug == null) {
          return const AppCard(
            header: AppSectionHeader(title: 'Execution IP'),
            child: Text('No execution IP is available for this membership.'),
          );
        }

        if (session.signupPlanTierFor(slug) == 'FREE') {
          return const AppCard(
            header: AppSectionHeader(title: 'Execution IP'),
            child: Text(
              'No static IP is assigned. Choose Silver, Gold or Platinum to become eligible for a static IP.',
            ),
          );
        }

        return _ExecutionIpCard(
          key: ValueKey((user?['id'] ?? user?['email'], slug)),
          apiClient: apiClient,
          organizationSlug: slug,
        );
      },
    );
  }
}

class _ExecutionIpCard extends StatefulWidget {
  const _ExecutionIpCard({
    super.key,
    required this.apiClient,
    required this.organizationSlug,
  });

  final ApiClient apiClient;
  final String organizationSlug;

  @override
  State<_ExecutionIpCard> createState() => _ExecutionIpCardState();
}

class _ExecutionIpCardState extends State<_ExecutionIpCard> {
  String? _status;
  String? _ip;
  String? _error;
  var _busy = false;

  @override
  void initState() {
    super.initState();
    _update();
  }

  Future<void> _update({bool request = false}) async {
    if (_busy || (request && _status != 'available')) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    final headers = {'X-Organization-Slug': widget.organizationSlug};
    try {
      const path = '/organizations/execution-ip/';
      final payload = request
          ? await widget.apiClient.post(
              path,
              body: <String, dynamic>{},
              headers: headers,
            )
          : await widget.apiClient.get(path, headers: headers);
      if (!mounted) return;
      final status = payload is Map ? payload['status'] : null;
      final ip = payload is Map ? payload['ip'] : null;
      setState(() {
        _ip = status == 'assigned' && ip is String && ip.trim().isNotEmpty
            ? ip.trim()
            : null;
        _status = switch (status) {
          'assigned' when _ip != null => 'assigned',
          'available' => 'available',
          'requested' => 'requested',
          'not_eligible' => 'not_eligible',
          _ => 'unavailable',
        };
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _error = request
            ? 'We could not confirm the request. Please try again.'
            : 'Could not check your execution IP. Refresh to try again.';
      });
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _copy(String ip) async {
    try {
      await Clipboard.setData(ClipboardData(text: ip));
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(const SnackBar(content: Text('Execution IP copied.')));
      }
    } on PlatformException {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Could not copy the execution IP.')),
        );
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final (label, variant, message) = switch (_status) {
      'assigned' => (
        'Assigned',
        AppStatusVariant.success,
        'Use this public IP when a broker asks for your execution IP.',
      ),
      'available' => (
        'Not assigned',
        AppStatusVariant.neutral,
        'Request a static IP for broker order execution in this organization.',
      ),
      'requested' => (
        'Request pending',
        AppStatusVariant.warning,
        'Your request is saved. Check back for an assigned IP.',
      ),
      'not_eligible' => (
        'Not assigned',
        AppStatusVariant.neutral,
        'No static IP is assigned. Choose Silver, Gold or Platinum to become eligible for a static IP.',
      ),
      'unavailable' => (
        'Unavailable',
        AppStatusVariant.neutral,
        'No execution IP is available for this membership.',
      ),
      _ => (
        null,
        AppStatusVariant.neutral,
        _busy ? 'Checking execution IP…' : null,
      ),
    };

    return AppCard(
      header: AppSectionHeader(
        title: 'Execution IP',
        trailing: IconButton(
          tooltip: 'Refresh execution IP',
          onPressed: _busy ? null : () => _update(),
          icon: const Icon(Icons.refresh_outlined),
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (label != null) ...[
            AppStatusBadge(label: label, variant: variant),
            const SizedBox(height: AppSpacing.s8),
          ],
          if (message != null) Text(message),
          if (_ip case final ip?)
            Row(
              children: [
                Flexible(
                  child: PrivacyValue(
                    value: ip,
                    kind: PrivacyKind.ip,
                    label: "execution IP",
                  ),
                ),
                IconButton(
                  tooltip: 'Copy execution IP',
                  onPressed: () => _copy(ip),
                  icon: const Icon(Icons.copy_outlined),
                ),
              ],
            ),
          if (_error case final error?) ...[
            const SizedBox(height: AppSpacing.s8),
            Text(
              error,
              style: TextStyle(color: Theme.of(context).colorScheme.error),
            ),
          ],
          if (_status == 'available') ...[
            const SizedBox(height: AppSpacing.s8),
            AppButton(
              text: 'Request a static IP',
              size: AppButtonSize.small,
              onPressed: _busy ? null : () => _update(request: true),
            ),
          ],
        ],
      ),
    );
  }
}
