import 'package:material_ui/material_ui.dart';

import '../../../../core/models/paginated_response.dart';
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
  });

  final InformationRepository? repository;
  final Uri? imageBaseUri;

  @override
  State<InformationHubScreen> createState() => _InformationHubScreenState();
}

class _InformationHubScreenState extends State<InformationHubScreen> {
  Future<PaginatedResponse<InformationPage>>? _pagesFuture;

  @override
  void initState() {
    super.initState();
    _loadPages();
  }

  @override
  void didUpdateWidget(covariant InformationHubScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!identical(oldWidget.repository, widget.repository)) {
      _loadPages();
    }
  }

  void _loadPages() {
    _pagesFuture = widget.repository?.fetchPages();
  }

  void _retry() {
    setState(_loadPages);
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return InformationScreenShell(
      title: 'Information Hub',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text('Information Hub', style: theme.textTheme.headlineLarge),
          const SizedBox(height: AppSpacing.s8),
          Text(
            'Published information, FAQs, announcements and risk disclosures.',
            style: theme.textTheme.bodyLarge,
          ),
          const SizedBox(height: AppSpacing.s24),
          AppSectionHeader(
            title: 'Information pages',
            subtitle: 'Content is shown when it has been published.',
          ),
          const SizedBox(height: AppSpacing.s12),
          if (widget.repository == null || _pagesFuture == null)
            const AppEmptyState(
              title: 'Information service unavailable',
              description:
                  'Public information is not configured in this build.',
              icon: Icon(Icons.info_outline_rounded),
            )
          else
            InformationLoadState<PaginatedResponse<InformationPage>>(
              future: _pagesFuture!,
              onRetry: _retry,
              builder: (context, response) =>
                  _buildPageCatalog(context, response.results),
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
                      onTap: () =>
                          Navigator.of(context)
                              .pushNamed(UserRoutes.informationFaqs),
                    ),
                  ),
                  SizedBox(
                    width: cardWidth,
                    child: InformationResourceCard(
                      title: 'Announcements',
                      description: 'Read current public announcements.',
                      icon: Icons.campaign_outlined,
                      onTap: () =>
                          Navigator.of(context)
                              .pushNamed(UserRoutes.informationAnnouncements),
                    ),
                  ),
                  SizedBox(
                    width: cardWidth,
                    child: InformationResourceCard(
                      title: 'Risk Disclosure',
                      description: 'Read active public risk disclosures.',
                      icon: Icons.shield_outlined,
                      onTap: () =>
                          Navigator.of(context)
                              .pushNamed(UserRoutes.informationRiskDisclosure),
                    ),
                  ),
                ],
              );
            },
          ),
        ],
      ),
    );
  }

  Widget _buildPageCatalog(BuildContext context, List<InformationPage> pages) {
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
  });

  final String slug;
  final String title;
  final String summary;
  final bool isPublished;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return AppCard(
      onTap: () => Navigator.of(context).pushNamed(
        UserRoutes.informationPage,
        arguments: InformationPageRouteArguments(slug: slug, title: title),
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
