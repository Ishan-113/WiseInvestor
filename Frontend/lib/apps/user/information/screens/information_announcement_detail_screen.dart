import 'package:material_ui/material_ui.dart';

import '../../../../shared/themes/app_spacing.dart';
import '../models/information_models.dart';
import '../widgets/information_content_blocks.dart';
import '../widgets/information_screen_widgets.dart';

class InformationAnnouncementDetailScreen extends StatelessWidget {
  const InformationAnnouncementDetailScreen({
    super.key,
    required this.announcement,
    this.imageBaseUri,
  });

  final PublicAnnouncement announcement;
  final Uri? imageBaseUri;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return InformationScreenShell(
      title: 'Announcement',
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
