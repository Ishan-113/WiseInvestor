import 'package:material_ui/material_ui.dart';

import '../../../../core/network/api_exception.dart';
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
  });

  final String slug;
  final String title;
  final InformationRepository? repository;
  final Uri? imageBaseUri;

  @override
  State<InformationPageScreen> createState() => _InformationPageScreenState();
}

class _InformationPageScreenState extends State<InformationPageScreen> {
  Future<InformationPage>? _pageFuture;

  @override
  void initState() {
    super.initState();
    _loadPage();
  }

  @override
  void didUpdateWidget(covariant InformationPageScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.slug != widget.slug ||
        !identical(oldWidget.repository, widget.repository)) {
      _loadPage();
    }
  }

  void _loadPage() {
    _pageFuture = widget.repository?.fetchPage(widget.slug);
  }

  void _retry() {
    setState(_loadPage);
  }

  @override
  Widget build(BuildContext context) {
    return InformationScreenShell(
      title: widget.title,
      child: widget.repository == null || _pageFuture == null
          ? const AppEmptyState(
              title: 'Information service unavailable',
              description: 'This page cannot be loaded right now.',
              icon: Icon(Icons.info_outline_rounded),
            )
          : InformationLoadState<InformationPage>(
              future: _pageFuture!,
              onRetry: _retry,
              errorBuilder: (context, error) {
                if (error is ApiException && error.statusCode == 404) {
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
        const SizedBox(height: AppSpacing.s8),
        Text(
          'Version ${page.version}'
          '${page.effectiveFrom == null ? '' : ' | Effective ${_formatDate(page.effectiveFrom!)}'}',
          style: theme.textTheme.bodySmall,
        ),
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
