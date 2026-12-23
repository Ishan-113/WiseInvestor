import 'package:material_ui/material_ui.dart';

import '../../../../core/models/paginated_response.dart';
import '../../../../core/organizations/organization_context_controller.dart';
import '../../../../core/organizations/organization_model.dart';
import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../data/information_repository.dart';
import '../models/information_models.dart';
import '../widgets/information_screen_widgets.dart';

class InformationFaqScreen extends StatefulWidget {
  const InformationFaqScreen({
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
  State<InformationFaqScreen> createState() => _InformationFaqScreenState();
}

class _InformationFaqScreenState extends State<InformationFaqScreen> {
  Future<PaginatedResponse<InformationFAQ>>? _faqsFuture;
  String? _loadedOrgSlug;

  @override
  void initState() {
    super.initState();
    widget.organizationContext?.addListener(_handleOrgChanged);
    _syncFaqsFuture(force: true);
  }

  @override
  void didUpdateWidget(covariant InformationFaqScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!identical(oldWidget.organizationContext, widget.organizationContext)) {
      oldWidget.organizationContext?.removeListener(_handleOrgChanged);
      widget.organizationContext?.addListener(_handleOrgChanged);
    }
    final nextOrgSlug = _scopeSlug;
    if (!identical(oldWidget.repository, widget.repository) ||
        nextOrgSlug != _loadedOrgSlug) {
      _syncFaqsFuture(force: true);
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
        _syncFaqsFuture(force: true);
      });
    }
  }

  void _syncFaqsFuture({bool force = false}) {
    final orgSlug = _scopeSlug;
    if (orgSlug == null) {
      _loadedOrgSlug = null;
      _faqsFuture = null;
      return;
    }
    if (!force && _loadedOrgSlug == orgSlug && _faqsFuture != null) {
      return;
    }
    _loadedOrgSlug = orgSlug;
    _faqsFuture = widget.repository?.fetchFaqs(organizationSlug: orgSlug);
  }

  void _retry() {
    setState(() {
      _syncFaqsFuture(force: true);
    });
  }

  @override
  Widget build(BuildContext context) {
    final selectedOrg = _currentOrganization;
    return InformationScreenShell(
      title: 'FAQs',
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
          : widget.repository == null || _faqsFuture == null
          ? const AppEmptyState(
              title: 'Information service unavailable',
              description: 'Published FAQs cannot be loaded right now.',
            )
          : InformationLoadState<PaginatedResponse<InformationFAQ>>(
              key: ValueKey<String>('info-faqs-${_scopeSlug}'),
              future: _faqsFuture!,
              onRetry: _retry,
              builder: (context, response) {
                if (response.results.isEmpty) {
                  return const AppEmptyState(
                    title: 'No published FAQs',
                    description: 'Approved questions and answers will appear here after publication.',
                    icon: Icon(Icons.quiz_outlined),
                  );
                }
                return Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(
                      'FAQs',
                      style: Theme.of(context).textTheme.headlineLarge,
                    ),
                    const SizedBox(height: AppSpacing.s16),
                    for (final faq in response.results)
                      Padding(
                        padding: const EdgeInsets.only(bottom: AppSpacing.s12),
                        child: AppCard(
                          padding: EdgeInsets.zero,
                          child: ExpansionTile(
                            title: Text(faq.question),
                            subtitle: faq.category.isEmpty
                                ? null
                                : Text(faq.category),
                            childrenPadding: const EdgeInsets.fromLTRB(
                              AppSpacing.s16,
                              0,
                              AppSpacing.s16,
                              AppSpacing.s16,
                            ),
                            children: [
                              Align(
                                alignment: Alignment.centerLeft,
                                child: Text(
                                  faq.answer,
                                  style: Theme.of(context).textTheme.bodyMedium,
                                ),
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
