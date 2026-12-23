import 'package:material_ui/material_ui.dart';

import '../../../../core/organizations/organization_context_controller.dart';
import '../../../../core/organizations/organization_model.dart';
import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../data/information_repository.dart';
import '../models/information_models.dart';
import '../widgets/information_screen_widgets.dart';

class InformationRiskDisclosureScreen extends StatefulWidget {
  const InformationRiskDisclosureScreen({
    super.key,
    required this.repository,
    this.organizationContext,
    this.organization,
    this.onSelectOrganization,
    this.allowOrganizationChange = true,
    this.platformScope = false,
  });

  final InformationRepository? repository;
  final OrganizationContextController? organizationContext;
  final OrganizationSummary? organization;
  final VoidCallback? onSelectOrganization;
  final bool allowOrganizationChange;
  final bool platformScope;

  @override
  State<InformationRiskDisclosureScreen> createState() =>
      _InformationRiskDisclosureScreenState();
}

class _InformationRiskDisclosureScreenState
    extends State<InformationRiskDisclosureScreen> {
  Future<List<PublicRiskDisclosure>>? _disclosuresFuture;
  String? _loadedOrgSlug;

  @override
  void initState() {
    super.initState();
    widget.organizationContext?.addListener(_handleOrgChanged);
    _syncDisclosuresFuture(force: true);
  }

  @override
  void didUpdateWidget(covariant InformationRiskDisclosureScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!identical(oldWidget.organizationContext, widget.organizationContext)) {
      oldWidget.organizationContext?.removeListener(_handleOrgChanged);
      widget.organizationContext?.addListener(_handleOrgChanged);
    }
    final nextOrgSlug = _scopeSlug;
    if (!identical(oldWidget.repository, widget.repository) ||
        nextOrgSlug != _loadedOrgSlug) {
      _syncDisclosuresFuture(force: true);
    }
  }

  @override
  void dispose() {
    widget.organizationContext?.removeListener(_handleOrgChanged);
    super.dispose();
  }

  OrganizationSummary? get _currentOrganization => widget.platformScope
      ? null
      : resolveInformationOrganization(
          explicitOrganization: widget.organization,
          controller: widget.organizationContext,
        );

  String? get _scopeSlug =>
      widget.platformScope ? '' : _currentOrganization?.slug;

  void _handleOrgChanged() {
    final nextSlug = _scopeSlug;
    if (nextSlug == _loadedOrgSlug) return;
    if (mounted) {
      setState(() {
        _syncDisclosuresFuture(force: true);
      });
    }
  }

  void _syncDisclosuresFuture({bool force = false}) {
    final orgSlug = _scopeSlug;
    if (orgSlug == null) {
      _loadedOrgSlug = null;
      _disclosuresFuture = null;
      return;
    }
    if (!force && _loadedOrgSlug == orgSlug && _disclosuresFuture != null) {
      return;
    }
    _loadedOrgSlug = orgSlug;
    _disclosuresFuture = widget.repository?.fetchRiskDisclosures(
      organizationSlug: orgSlug,
    );
  }

  void _retry() {
    setState(() {
      _syncDisclosuresFuture(force: true);
    });
  }

  @override
  Widget build(BuildContext context) {
    final selectedOrg = _currentOrganization;
    return InformationScreenShell(
      title: 'Risk Disclosure',
      organization: selectedOrg,
      onChangeOrganization: widget.allowOrganizationChange
          ? (widget.onSelectOrganization ??
                (widget.organizationContext != null
                    ? () => widget.organizationContext!.clearSelection()
                    : null))
          : null,
      child: selectedOrg == null && !widget.platformScope
          ? InformationOrganizationPrompt(
              organizationContext: widget.organizationContext,
              onSelectOrganization: widget.onSelectOrganization,
            )
          : widget.repository == null || _disclosuresFuture == null
          ? const AppEmptyState(
              title: 'Information service unavailable',
              description: 'Risk disclosures cannot be loaded right now.',
            )
          : InformationLoadState<List<PublicRiskDisclosure>>(
              key: ValueKey<String>('info-risk-${_scopeSlug}'),
              future: _disclosuresFuture!,
              onRetry: _retry,
              builder: (context, disclosures) {
                if (disclosures.isEmpty) {
                  return const AppEmptyState(
                    title: 'No active public risk disclosures',
                    description: 'Active public risk disclosures for this organization will appear here.',
                    icon: Icon(Icons.shield_outlined),
                  );
                }
                return Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(
                      'Risk Disclosure',
                      style: Theme.of(context).textTheme.headlineLarge,
                    ),
                    const SizedBox(height: AppSpacing.s16),
                    for (final disclosure in disclosures)
                      Padding(
                        padding: const EdgeInsets.only(bottom: AppSpacing.s12),
                        child: AppCard(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                disclosure.title,
                                style: Theme.of(context).textTheme.titleLarge,
                              ),
                              const SizedBox(height: AppSpacing.s8),
                              Text(
                                'Version ${disclosure.version}'
                                ' | ${_formatDate(disclosure.effectiveFrom)}',
                                style: Theme.of(context).textTheme.bodySmall,
                              ),
                              const SizedBox(height: AppSpacing.s16),
                              SelectableText(
                                disclosure.content,
                                style: Theme.of(context).textTheme.bodyMedium,
                              ),
                            ],
                          ),
                        ),
                      ),
                  ],
                );
              },
            ),
    );
  }
}

String _formatDate(DateTime date) =>
    '${date.year.toString().padLeft(4, '0')}-'
    '${date.month.toString().padLeft(2, '0')}-'
    '${date.day.toString().padLeft(2, '0')}';
