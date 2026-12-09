import 'package:material_ui/material_ui.dart';

import '../../../../core/organizations/organization_model.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../models/information_models.dart';
import '../widgets/information_content_blocks.dart';
import '../widgets/information_screen_widgets.dart';

class InformationAnnouncementDetailScreen extends StatelessWidget {
  const InformationAnnouncementDetailScreen({
    super.key,
    required this.announcement,
    this.imageBaseUri,
    this.organization,
  });

  final PublicAnnouncement announcement;
  final Uri? imageBaseUri;
  final OrganizationSummary? organization;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final effectiveOrg =
        organization ??
        (announcement.organizationId != null &&
                announcement.organizationSlug != null &&
                announcement.organizationName != null
            ? OrganizationSummary(
                id: announcement.organizationId!,
                name: announcement.organizationName!,
                slug: announcement.organizationSlug!,
              )
            : null);

    return InformationScreenShell(
      title: 'Announcement',
      organization: effectiveOrg,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(announcement.title, style: theme.textTheme.headlineLarge),
          const SizedBox(height: AppSpacing.s8),
          Text(announcement.summary, style: theme.textTheme.bodyLarge),
          const SizedBox(height: AppSpacing.s8),
          Text(
            _formatDate(announcement.publishedAt),
            style: theme.textTheme.bodySmall,
          ),
          const SizedBox(height: AppSpacing.s24),
          InformationContentBlocks(
            blocks: announcement.contentBlocks,
            imageBaseUri: imageBaseUri,
          ),
        ],
      ),
    );
  }
}

String _formatDate(DateTime date) =>
    '${date.year.toString().padLeft(4, '0')}-'
    '${date.month.toString().padLeft(2, '0')}-'
    '${date.day.toString().padLeft(2, '0')}';
