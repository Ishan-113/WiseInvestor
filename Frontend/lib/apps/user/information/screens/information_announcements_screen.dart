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

class InformationAnnouncementsScreen extends StatefulWidget {
  const InformationAnnouncementsScreen({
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
  State<InformationAnnouncementsScreen> createState() =>
      _InformationAnnouncementsScreenState();
}

class _InformationAnnouncementsScreenState
    extends State<InformationAnnouncementsScreen> {
  Future<PaginatedResponse<PublicAnnouncement>>? _announcementsFuture;
  String? _loadedOrgSlug;

  @override
  void initState() {
    super.initState();
    widget.organizationContext?.addListener(_handleOrgChanged);
    _syncAnnouncementsFuture(force: true);
  }

  @override
  void didUpdateWidget(covariant InformationAnnouncementsScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!identical(oldWidget.organizationContext, widget.organizationContext)) {
      oldWidget.organizationContext?.removeListener(_handleOrgChanged);
      widget.organizationContext?.addListener(_handleOrgChanged);
    }
    final nextOrgSlug = _scopeSlug;
    if (!identical(oldWidget.repository, widget.repository) ||
        nextOrgSlug != _loadedOrgSlug) {
      _syncAnnouncementsFuture(force: true);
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
        _syncAnnouncementsFuture(force: true);
      });
    }
  }

  void _syncAnnouncementsFuture({bool force = false}) {
    final orgSlug = _scopeSlug;
    if (orgSlug == null) {
      _loadedOrgSlug = null;
      _announcementsFuture = null;
      return;
    }
    if (!force && _loadedOrgSlug == orgSlug && _announcementsFuture != null) {
      return;
    }
    _loadedOrgSlug = orgSlug;
    _announcementsFuture = widget.repository?.fetchAnnouncements(
      organizationSlug: orgSlug,
    );
  }

  void _retry() {
    setState(() {
      _syncAnnouncementsFuture(force: true);
    });
  }

  @override
  Widget build(BuildContext context) {
    final selectedOrg = _currentOrganization;
    return InformationScreenShell(
      title: 'Announcements',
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
          : widget.repository == null || _announcementsFuture == null
          ? const AppEmptyState(
              title: 'Information service unavailable',
              description: 'Public announcements cannot be loaded right now.',
            )
          : InformationLoadState<PaginatedResponse<PublicAnnouncement>>(
              key: ValueKey<String>('info-announcements-${_scopeSlug}'),
              future: _announcementsFuture!,
              onRetry: _retry,
              builder: (context, response) {
                if (response.results.isEmpty) {
                  return const AppEmptyState(
                    title: 'No current announcements',
                    description:
                        'Current public announcements will appear here.',
                    icon: Icon(Icons.campaign_outlined),
                  );
                }
                return Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(
                      'Announcements',
                      style: Theme.of(context).textTheme.headlineLarge,
                    ),
                    const SizedBox(height: AppSpacing.s16),
                    for (final announcement in response.results)
                      Padding(
                        padding: const EdgeInsets.only(bottom: AppSpacing.s12),
                        child: AppCard(
                          onTap: () => Navigator.of(context).pushNamed(
                            widget.platformScope || selectedOrg == null
                                ? UserRoutes.informationAnnouncementDetail
                                : UserRoutes.tenant(
                                    selectedOrg.slug,
                                    UserRoutes.informationAnnouncementDetail,
                                  ),
                            arguments: widget.platformScope
                                ? {
                                    'platform': true,
                                    'announcement': announcement,
                                  }
                                : announcement,
                          ),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                announcement.title,
                                style: Theme.of(context).textTheme.titleMedium,
                              ),
                              const SizedBox(height: AppSpacing.s8),
                              Text(
                                announcement.summary,
                                style: Theme.of(context).textTheme.bodyMedium,
                              ),
                              const SizedBox(height: AppSpacing.s8),
                              Text(
                                _formatDate(announcement.publishedAt),
                                style: Theme.of(context).textTheme.bodySmall,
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
