import 'package:material_ui/material_ui.dart';

import '../../../../core/models/paginated_response.dart';
import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../navigation/user_routes.dart';
import '../data/information_repository.dart';
import '../models/information_models.dart';
import '../widgets/information_screen_widgets.dart';

class InformationAnnouncementsScreen extends StatefulWidget {
  const InformationAnnouncementsScreen({super.key, required this.repository});

  final InformationRepository? repository;

  @override
  State<InformationAnnouncementsScreen> createState() =>
      _InformationAnnouncementsScreenState();
}

class _InformationAnnouncementsScreenState
    extends State<InformationAnnouncementsScreen> {
  Future<PaginatedResponse<PublicAnnouncement>>? _announcementsFuture;

  @override
  void initState() {
    super.initState();
    _loadAnnouncements();
  }

  @override
  void didUpdateWidget(covariant InformationAnnouncementsScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!identical(oldWidget.repository, widget.repository)) {
      _loadAnnouncements();
    }
  }

  void _loadAnnouncements() {
    _announcementsFuture = widget.repository?.fetchAnnouncements();
  }

  void _retry() {
    setState(_loadAnnouncements);
  }

  @override
  Widget build(BuildContext context) {
    return InformationScreenShell(
      title: 'Announcements',
      child: widget.repository == null || _announcementsFuture == null
          ? const AppEmptyState(
              title: 'Information service unavailable',
              description: 'Public announcements cannot be loaded right now.',
            )
          : InformationLoadState<PaginatedResponse<PublicAnnouncement>>(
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
                            UserRoutes.informationAnnouncementDetail,
                            arguments: announcement,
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
