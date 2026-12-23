import 'package:material_ui/material_ui.dart';

import '../../../../core/models/paginated_response.dart';
import '../../../../core/organizations/organization_context_controller.dart';
import '../../../../core/organizations/organization_model.dart';
import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../navigation/user_routes.dart';
import '../data/information_repository.dart';
import '../models/information_models.dart';
import '../widgets/information_screen_widgets.dart';
import 'information_page_catalog.dart';

class InformationHubScreen extends StatefulWidget {
  const InformationHubScreen({
    super.key,
    required this.repository,
    this.imageBaseUri,
    this.organizationContext,
    this.organization,
    this.onSelectOrganization,
    this.allowOrganizationChange = true,
  });

  final InformationRepository? repository;
  final Uri? imageBaseUri;
  final OrganizationContextController? organizationContext;
  final OrganizationSummary? organization;
  final VoidCallback? onSelectOrganization;
  final bool allowOrganizationChange;

  @override
  State<InformationHubScreen> createState() => _InformationHubScreenState();
}

class _InformationHubScreenState extends State<InformationHubScreen> {
  @override
  void initState() {
    super.initState();
    widget.organizationContext?.addListener(_onOrgChanged);
    _scheduleLoadOrganizations();
  }

  @override
  void didUpdateWidget(covariant InformationHubScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!identical(oldWidget.organizationContext, widget.organizationContext)) {
      oldWidget.organizationContext?.removeListener(_onOrgChanged);
      widget.organizationContext?.addListener(_onOrgChanged);
      _scheduleLoadOrganizations();
    }
  }

  @override
  void dispose() {
    widget.organizationContext?.removeListener(_onOrgChanged);
    super.dispose();
  }

  void _scheduleLoadOrganizations() {
    final orgContext = widget.organizationContext;
    if (orgContext == null ||
        orgContext.hasLoaded ||
        orgContext.isLoading ||
        !orgContext.canLoad) {
      return;
    }
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) {
        orgContext.ensureLoaded();
      }
    });
  }

  void _onOrgChanged() {
    if (mounted) setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    final selectedOrg = resolveInformationOrganization(
      explicitOrganization: widget.organization,
      controller: widget.organizationContext,
    );

    return InformationScreenShell(
      title: 'Information Hub',
      organization: selectedOrg,
      onChangeOrganization: widget.allowOrganizationChange
          ? (widget.onSelectOrganization ??
                (widget.organizationContext != null
                    ? () => widget.organizationContext!.clearSelection()
                    : null))
          : null,
      child: InformationHubContent(
        repository: widget.repository,
        imageBaseUri: widget.imageBaseUri,
        organizationContext: widget.organizationContext,
        organization: widget.organization,
        onSelectOrganization: widget.onSelectOrganization,
      ),
    );
  }
}

class InformationHubContent extends StatefulWidget {
  const InformationHubContent({
    super.key,
    required this.repository,
    this.imageBaseUri,
    this.organizationContext,
    this.organization,
    this.onSelectOrganization,
    this.promptActionLabel = 'Select Organization',
  });

  final InformationRepository? repository;
  final Uri? imageBaseUri;
  final OrganizationContextController? organizationContext;
  final OrganizationSummary? organization;
  final VoidCallback? onSelectOrganization;
  final String promptActionLabel;

  @override
  State<InformationHubContent> createState() => _InformationHubContentState();
}

class _InformationHubContentState extends State<InformationHubContent> {
  Future<PaginatedResponse<InformationPage>>? _pagesFuture;
  String? _loadedOrgSlug;

  @override
  void initState() {
    super.initState();
    widget.organizationContext?.addListener(_handleOrganizationChange);
    _syncPagesFuture(force: true);
  }

  @override
  void didUpdateWidget(covariant InformationHubContent oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!identical(oldWidget.organizationContext, widget.organizationContext)) {
      oldWidget.organizationContext?.removeListener(_handleOrganizationChange);
      widget.organizationContext?.addListener(_handleOrganizationChange);
    }
    final nextOrgSlug = _currentOrganization?.slug;
    if (!identical(oldWidget.repository, widget.repository) ||
        nextOrgSlug != _loadedOrgSlug) {
      _syncPagesFuture(force: true);
    }
  }

  @override
  void dispose() {
    widget.organizationContext?.removeListener(_handleOrganizationChange);
    super.dispose();
  }

  OrganizationSummary? get _currentOrganization =>
      resolveInformationOrganization(
        explicitOrganization: widget.organization,
        controller: widget.organizationContext,
      );

  void _handleOrganizationChange() {
    final nextSlug = _currentOrganization?.slug;
    if (nextSlug == _loadedOrgSlug) return;
    if (mounted) {
      setState(() {
        _syncPagesFuture(force: true);
      });
    }
  }

  void _syncPagesFuture({bool force = false}) {
    final org = _currentOrganization;
    if (org == null) {
      _loadedOrgSlug = null;
      _pagesFuture = null;
      return;
    }
    if (!force && _loadedOrgSlug == org.slug && _pagesFuture != null) {
      return;
    }
    _loadedOrgSlug = org.slug;
    _pagesFuture = widget.repository?.fetchPages(organizationSlug: org.slug);
  }

  void _retry() {
    setState(() {
      _syncPagesFuture(force: true);
    });
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final selectedOrg = _currentOrganization;

    if (selectedOrg == null) {
      return InformationOrganizationPrompt(
        organizationContext: widget.organizationContext,
        onSelectOrganization: widget.onSelectOrganization,
        actionLabel: widget.promptActionLabel,
      );
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text('Information Hub', style: theme.textTheme.headlineLarge),
        const SizedBox(height: AppSpacing.s8),
        Text(
          'Published information, FAQs, announcements and risk disclosures for ${selectedOrg.name}.',
          style: theme.textTheme.bodyLarge,
        ),
        const SizedBox(height: AppSpacing.s24),
        const AppSectionHeader(
          title: 'Information pages',
          subtitle: 'Content is shown when it has been published.',
        ),
        const SizedBox(height: AppSpacing.s12),
        if (widget.repository == null || _pagesFuture == null)
          const AppEmptyState(
            title: 'Information service unavailable',
            description: 'Public information is not configured in this build.',
            icon: Icon(Icons.info_outline_rounded),
          )
        else
          InformationLoadState<PaginatedResponse<InformationPage>>(
            key: ValueKey<String>('info-hub-pages-${selectedOrg.slug}'),
            future: _pagesFuture!,
            onRetry: _retry,
            builder: (context, response) =>
                _buildPageCatalog(context, selectedOrg, response.results),
          ),
        const SizedBox(height: AppSpacing.s24),
        const AppSectionHeader(title: 'Resources'),
        const SizedBox(height: AppSpacing.s12),
        LayoutBuilder(
          builder: (context, constraints) {
            final width = constraints.maxWidth;
            final columns = width >= 820 ? 3 : (width >= 540 ? 2 : 1);
            final cardWidth =
                (width - (AppSpacing.s12 * (columns - 1))) / columns;
            return Wrap(
              spacing: AppSpacing.s12,
              runSpacing: AppSpacing.s12,
              children: [
                SizedBox(
                  width: cardWidth,
                  child: InformationResourceCard(
                    title: 'FAQs',
                    description: 'Browse published questions and answers.',
                    icon: Icons.quiz_outlined,
                    onTap: () => Navigator.of(context).pushNamed(
                      widget.organizationContext == null &&
                              widget.organization != null
                          ? UserRoutes.tenant(
                              selectedOrg.slug,
                              UserRoutes.informationFaqs,
                            )
                          : UserRoutes.informationFaqs,
                      arguments: selectedOrg,
                    ),
                  ),
                ),
                SizedBox(
                  width: cardWidth,
                  child: InformationResourceCard(
                    title: 'Announcements',
                    description: 'Read current public announcements.',
                    icon: Icons.campaign_outlined,
                    onTap: () => Navigator.of(context).pushNamed(
                      widget.organizationContext == null &&
                              widget.organization != null
                          ? UserRoutes.tenant(
                              selectedOrg.slug,
                              UserRoutes.informationAnnouncements,
                            )
                          : UserRoutes.informationAnnouncements,
                      arguments: selectedOrg,
                    ),
                  ),
                ),
                SizedBox(
                  width: cardWidth,
                  child: InformationResourceCard(
                    title: 'Risk Disclosure',
                    description: 'Read active public risk disclosures.',
                    icon: Icons.shield_outlined,
                    onTap: () => Navigator.of(context).pushNamed(
                      widget.organizationContext == null &&
                              widget.organization != null
                          ? UserRoutes.tenant(
                              selectedOrg.slug,
                              UserRoutes.informationRiskDisclosure,
                            )
                          : UserRoutes.informationRiskDisclosure,
                      arguments: selectedOrg,
                    ),
                  ),
                ),
              ],
            );
          },
        ),
      ],
    );
  }

  Widget _buildPageCatalog(
    BuildContext context,
    OrganizationSummary selectedOrg,
    List<InformationPage> pages,
  ) {
    final bySlug = <String, InformationPage>{
      for (final page in pages) page.slug: page,
    };
    final knownSlugs = informationPageCatalog
        .map((entry) => entry.slug)
        .toSet();
    final additionalPages = pages
        .where((page) => !knownSlugs.contains(page.slug))
        .toList(growable: false);

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (pages.isEmpty)
          const AppEmptyState(
            title: 'No published information pages',
            description:
                'Approved page content will appear here after publication.',
            icon: Icon(Icons.description_outlined),
            padding: EdgeInsets.all(AppSpacing.s16),
          ),
        LayoutBuilder(
          builder: (context, constraints) {
            final width = constraints.maxWidth;
            final columns = width >= 820 ? 3 : (width >= 540 ? 2 : 1);
            final cardWidth =
                (width - (AppSpacing.s12 * (columns - 1))) / columns;
            return Wrap(
              spacing: AppSpacing.s12,
              runSpacing: AppSpacing.s12,
              children: [
                for (final entry in informationPageCatalog)
                  SizedBox(
                    width: cardWidth,
                    child: _PageCatalogCard(
                      slug: entry.slug,
                      title: bySlug[entry.slug]?.title ?? entry.title,
                      summary: bySlug[entry.slug]?.summary ?? '',
                      isPublished: bySlug.containsKey(entry.slug),
                      organization: selectedOrg,
                      tenantScoped:
                          widget.organizationContext == null &&
                          widget.organization != null,
                    ),
                  ),
                for (final page in additionalPages)
                  SizedBox(
                    width: cardWidth,
                    child: _PageCatalogCard(
                      slug: page.slug,
                      title: page.title,
                      summary: page.summary,
                      isPublished: true,
                      organization: selectedOrg,
                      tenantScoped:
                          widget.organizationContext == null &&
                          widget.organization != null,
                    ),
                  ),
              ],
            );
          },
        ),
      ],
    );
  }
}

class _PageCatalogCard extends StatelessWidget {
  const _PageCatalogCard({
    required this.slug,
    required this.title,
    required this.summary,
    required this.isPublished,
    required this.organization,
    this.tenantScoped = false,
  });

  final String slug;
  final String title;
  final String summary;
  final bool isPublished;
  final OrganizationSummary organization;
  final bool tenantScoped;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return AppCard(
      onTap: () => Navigator.of(context).pushNamed(
        tenantScoped
            ? UserRoutes.tenant(
                organization.slug,
                '${UserRoutes.informationPage}/$slug',
              )
            : UserRoutes.informationPage,
        arguments: InformationPageRouteArguments(
          slug: slug,
          title: title,
          organization: organization,
        ),
      ),
      padding: const EdgeInsets.all(AppSpacing.s16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(title, style: theme.textTheme.titleMedium),
          const SizedBox(height: AppSpacing.s8),
          if (summary.isNotEmpty)
            Text(summary, style: theme.textTheme.bodySmall)
          else
            Text(
              isPublished
                  ? 'Published information'
                  : 'Approved content has not been published.',
              style: theme.textTheme.bodySmall,
            ),
          const SizedBox(height: AppSpacing.s12),
          AppStatusBadge(
            label: isPublished ? 'Published' : 'Not published',
            variant: isPublished
                ? AppStatusVariant.success
                : AppStatusVariant.neutral,
          ),
        ],
      ),
    );
  }
}
