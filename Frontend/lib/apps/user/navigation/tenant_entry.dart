import 'package:material_ui/material_ui.dart';

import '../../../core/authentication/auth_service.dart';
import '../../../core/organizations/organization_api_service.dart';
import '../../../core/organizations/organization_context_controller.dart';
import '../../../core/organizations/organization_model.dart';
import '../app/user_theme.dart';

bool sessionBelongsTo(AuthService auth, String slug) {
  if (auth.tenantScope != null && auth.tenantScope != slug) return false;
  final memberships = auth.session.user?['organizations'];
  return memberships is List &&
      memberships.whereType<Map>().any(
        (entry) =>
            entry['organization_slug'] == slug && entry['is_active'] != false,
      );
}

class TenantEntry extends StatefulWidget {
  const TenantEntry({
    super.key,
    required this.slug,
    required this.service,
    required this.authService,
    required this.organizationContext,
    required this.selectForAuth,
    required this.builder,
  });
  final String slug;
  final OrganizationApiService? service;
  final AuthService authService;
  final OrganizationContextController organizationContext;
  final bool selectForAuth;
  final Widget Function(BuildContext, OrganizationSummary) builder;

  @override
  State<TenantEntry> createState() => _TenantEntryState();
}

class _TenantEntryState extends State<TenantEntry> {
  late Future<OrganizationSummary?> _organization;

  @override
  void initState() {
    super.initState();
    _organization = _load();
  }

  Future<OrganizationSummary?> _load() async {
    final service = widget.service;
    if (service == null) return null;
    final org = await service.fetchBySlug(widget.slug);
    if (org != null &&
        mounted &&
        (widget.selectForAuth ||
            widget.authService.tenantScope == widget.slug) &&
        (!widget.authService.isAuthenticated ||
            sessionBelongsTo(widget.authService, org.slug))) {
      await widget.organizationContext.selectOrganization(org);
    }
    return org;
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<OrganizationSummary?>(
    future: _organization,
    builder: (context, snapshot) {
      if (snapshot.connectionState != ConnectionState.done) {
        return Scaffold(
          body: Center(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                const CircularProgressIndicator(),
                const SizedBox(height: 16),
                Text(
                  widget.slug.replaceAll(RegExp(r'[-_]'), ' ').toUpperCase(),
                ),
              ],
            ),
          ),
        );
      }
      final org = snapshot.data;
      if (org != null) {
        // Scope branding to this exact fetched route, not the prior selected tenant.
        return Theme(
          data: UserTheme.forTenant(
            org.brandColor,
            Theme.of(context).brightness,
          ),
          child: Builder(builder: (context) => widget.builder(context, org)),
        );
      }
      return Scaffold(
        body: Center(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Text('Organization unavailable'),
              const SizedBox(height: 8),
              Text(
                snapshot.hasError
                    ? 'Could not load this organization.'
                    : 'This organization does not exist or is inactive.',
              ),
              if (snapshot.hasError)
                TextButton(
                  onPressed: () => setState(() => _organization = _load()),
                  child: const Text('Try again'),
                ),
              TextButton(
                onPressed: () =>
                    Navigator.of(context)
                        .pushNamedAndRemoveUntil('/', (_) => false),
                child: const Text('WiseInvestor home'),
              ),
            ],
          ),
        ),
      );
    },
  );
}
