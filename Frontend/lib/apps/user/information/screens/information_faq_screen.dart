import 'package:material_ui/material_ui.dart';

import '../../../../core/models/paginated_response.dart';
import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../data/information_repository.dart';
import '../models/information_models.dart';
import '../widgets/information_screen_widgets.dart';

class InformationFaqScreen extends StatefulWidget {
  const InformationFaqScreen({super.key, required this.repository});

  final InformationRepository? repository;

  @override
  State<InformationFaqScreen> createState() => _InformationFaqScreenState();
}

class _InformationFaqScreenState extends State<InformationFaqScreen> {
  Future<PaginatedResponse<InformationFAQ>>? _faqsFuture;

  @override
  void initState() {
    super.initState();
    _loadFaqs();
  }

  @override
  void didUpdateWidget(covariant InformationFaqScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!identical(oldWidget.repository, widget.repository)) {
      _loadFaqs();
    }
  }

  void _loadFaqs() {
    _faqsFuture = widget.repository?.fetchFaqs();
  }

  void _retry() {
    setState(_loadFaqs);
  }

  @override
  Widget build(BuildContext context) {
    return InformationScreenShell(
      title: 'FAQs',
      child: widget.repository == null || _faqsFuture == null
          ? const AppEmptyState(
              title: 'Information service unavailable',
              description: 'Published FAQs cannot be loaded right now.',
            )
          : InformationLoadState<PaginatedResponse<InformationFAQ>>(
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
