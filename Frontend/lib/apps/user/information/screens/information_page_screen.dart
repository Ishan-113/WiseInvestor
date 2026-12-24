import 'package:material_ui/material_ui.dart';

import '../../../../core/network/api_exception.dart';
import '../../../../core/organizations/organization_context_controller.dart';
import '../../../../core/organizations/organization_model.dart';
import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../data/information_repository.dart';
import '../models/information_models.dart';
import '../widgets/information_content_blocks.dart';
import '../widgets/information_screen_widgets.dart';

class InformationPageScreen extends StatefulWidget {
  const InformationPageScreen({
    super.key,
    required this.slug,
    required this.title,
    required this.repository,
    this.imageBaseUri,
    this.organizationContext,
    this.organization,
    this.onSelectOrganization,
    this.allowOrganizationChange = true,
    this.platformScope = false,
  });

  final String slug;
  final String title;
  final InformationRepository? repository;
  final Uri? imageBaseUri;
  final OrganizationContextController? organizationContext;
  final OrganizationSummary? organization;
  final VoidCallback? onSelectOrganization;
  final bool allowOrganizationChange;
  final bool platformScope;

  @override
  State<InformationPageScreen> createState() => _InformationPageScreenState();
}

class _InformationPageScreenState extends State<InformationPageScreen> {
  Future<InformationPage>? _pageFuture;
  String? _loadedOrgSlug;

  @override
  void initState() {
    super.initState();
    widget.organizationContext?.addListener(_handleOrgChanged);
    _syncPageFuture(force: true);
  }

  @override
  void didUpdateWidget(covariant InformationPageScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!identical(oldWidget.organizationContext, widget.organizationContext)) {
      oldWidget.organizationContext?.removeListener(_handleOrgChanged);
      widget.organizationContext?.addListener(_handleOrgChanged);
    }
    final nextOrgSlug = _scopeSlug;
    if (oldWidget.slug != widget.slug ||
        !identical(oldWidget.repository, widget.repository) ||
        nextOrgSlug != _loadedOrgSlug) {
      _syncPageFuture(force: true);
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
        _syncPageFuture(force: true);
      });
    }
  }

  void _syncPageFuture({bool force = false}) {
    final orgSlug = _scopeSlug;
    if (orgSlug == null) {
      _loadedOrgSlug = null;
      _pageFuture = null;
      return;
    }
    if (!force && _loadedOrgSlug == orgSlug && _pageFuture != null) {
      return;
    }
    _loadedOrgSlug = orgSlug;
    _pageFuture = widget.repository?.fetchPage(
      widget.slug,
      organizationSlug: orgSlug,
    );
  }

  void _retry() {
    setState(() {
      _syncPageFuture(force: true);
    });
  }

  @override
  Widget build(BuildContext context) {
    final selectedOrg = _currentOrganization;
    final canChangeOrganization =
        widget.allowOrganizationChange && widget.slug != 'help-support';
    return InformationScreenShell(
      title: widget.title,
      organization: selectedOrg,
      onChangeOrganization: canChangeOrganization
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
          : widget.repository == null || _pageFuture == null
          ? const AppEmptyState(
              title: 'Information service unavailable',
              description: 'This page cannot be loaded right now.',
              icon: Icon(Icons.info_outline_rounded),
            )
          : InformationLoadState<InformationPage>(
              key: ValueKey<String>('info-page-${_scopeSlug}-${widget.slug}'),
              future: _pageFuture!,
              onRetry: _retry,
              errorBuilder: (context, error) {
                if (error is ApiException && error.statusCode == 404) {
                  if (widget.slug == 'customer-reviews') {
                    return const AppEmptyState(
                      title: 'No reviews published yet',
                      description: 'Customer feedback will appear here when the organization publishes it.',
                      icon: Icon(Icons.rate_review_outlined),
                    );
                  }
                  return const AppEmptyState(
                    title: 'Content not published',
                    description: 'Approved information for this page is not currently available.',
                    icon: Icon(Icons.description_outlined),
                  );
                }
                return AppErrorState(
                  title: 'Unable to load ${widget.title}',
                  description: informationErrorDescription(error),
                  onRetry: _retry,
                );
              },
              builder: (context, page) => _buildPage(context, page),
            ),
    );
  }

  Widget _buildPage(BuildContext context, InformationPage page) {
    final theme = Theme.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(page.title, style: theme.textTheme.headlineLarge),
        if (page.summary.isNotEmpty) ...[
          const SizedBox(height: AppSpacing.s8),
          Text(page.summary, style: theme.textTheme.bodyLarge),
        ],
        if (page.effectiveFrom != null) ...[
          const SizedBox(height: AppSpacing.s8),
          Text(
            'Effective ${_formatDate(page.effectiveFrom!)}',
            style: theme.textTheme.bodySmall,
          ),
        ],
        const SizedBox(height: AppSpacing.s24),
        InformationContentBlocks(
          blocks: page.contentBlocks,
          imageBaseUri: widget.imageBaseUri,
        ),
      ],
    );
  }
}

String _formatDate(DateTime date) =>
    '${date.year.toString().padLeft(4, '0')}-'
    '${date.month.toString().padLeft(2, '0')}-'
    '${date.day.toString().padLeft(2, '0')}';
