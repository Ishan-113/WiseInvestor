import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../data/information_repository.dart';
import '../models/information_models.dart';
import '../widgets/information_screen_widgets.dart';

class InformationRiskDisclosureScreen extends StatefulWidget {
  const InformationRiskDisclosureScreen({super.key, required this.repository});

  final InformationRepository? repository;

  @override
  State<InformationRiskDisclosureScreen> createState() =>
      _InformationRiskDisclosureScreenState();
}

class _InformationRiskDisclosureScreenState
    extends State<InformationRiskDisclosureScreen> {
  Future<List<PublicRiskDisclosure>>? _disclosuresFuture;

  @override
  void initState() {
    super.initState();
    _loadDisclosures();
  }

  @override
  void didUpdateWidget(covariant InformationRiskDisclosureScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!identical(oldWidget.repository, widget.repository)) {
      _loadDisclosures();
    }
  }

  void _loadDisclosures() {
    _disclosuresFuture = widget.repository?.fetchRiskDisclosures();
  }

  void _retry() {
    setState(_loadDisclosures);
  }

  @override
  Widget build(BuildContext context) {
    return InformationScreenShell(
      title: 'Risk Disclosure',
      child: widget.repository == null || _disclosuresFuture == null
          ? const AppEmptyState(
              title: 'Information service unavailable',
              description: 'Risk disclosures cannot be loaded right now.',
            )
          : InformationLoadState<List<PublicRiskDisclosure>>(
              future: _disclosuresFuture!,
              onRetry: _retry,
              builder: (context, disclosures) {
                if (disclosures.isEmpty) {
                  return const AppEmptyState(
                    title: 'No active public risk disclosures',
                    description:
                        'Active global risk disclosures will appear here.',
                    icon: Icon(Icons.shield_outlined),
                  );
                }
                return Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(
                      'Risk Disclosure',
                      style: Theme.of(context).textTheme.headlineLarge,
                    ),
                    const SizedBox(height: AppSpacing.s16),
                    for (final disclosure in disclosures)
                      Padding(
                        padding: const EdgeInsets.only(bottom: AppSpacing.s12),
                        child: AppCard(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                disclosure.title,
                                style: Theme.of(context).textTheme.titleLarge,
                              ),
                              const SizedBox(height: AppSpacing.s8),
                              Text(
                                'Version ${disclosure.version}'
                                ' | ${_formatDate(disclosure.effectiveFrom)}',
                                style: Theme.of(context).textTheme.bodySmall,
                              ),
                              const SizedBox(height: AppSpacing.s16),
                              SelectableText(
                                disclosure.content,
                                style: Theme.of(context).textTheme.bodyMedium,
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
