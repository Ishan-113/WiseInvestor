import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../shared/broker_boundary.dart';
import '../../trading/data/order_repository.dart';
import '../data/recommendation_repository.dart';
import '../data/suggestion_decision_repository.dart';
import 'suggestions_workspace.dart';

/// Full-screen route wrapper around [SuggestionsWorkspace] used when pushing
/// Suggestions from Dashboard, Markets, or Watchlist.
class RecommendationsScreen extends StatelessWidget {
  RecommendationsScreen({
    super.key,
    required this.recommendationRepository,
    SuggestionDecisionRepository? decisionRepository,
    this.brokerRepository,
    this.orderRepository,
    this.onOpenAccount,
    this.onOpenOrders,
    this.clock,
  }) : decisionRepository =
           decisionRepository ??
           LocalSuggestionDecisionRepository(persistToStorage: false);

  final RecommendationRepository recommendationRepository;
  final SuggestionDecisionRepository decisionRepository;
  final BrokerConnectionRepository? brokerRepository;
  final OrderRepository? orderRepository;
  final VoidCallback? onOpenAccount;
  final VoidCallback? onOpenOrders;
  final DateTime Function()? clock;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Recommendations')),
      body: LayoutBuilder(
        builder: (context, constraints) {
          final screenType = AppBreakpoints.getScreenType(
            MediaQuery.sizeOf(context).width,
          );
          final hPad = screenType == AppScreenType.mobile
              ? AppSpacing.s16
              : AppSpacing.s24;

          return SingleChildScrollView(
            padding: EdgeInsets.symmetric(
              horizontal: hPad,
              vertical: AppSpacing.s24,
            ),
            child: Align(
              alignment: Alignment.topCenter,
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 1200),
                child: SuggestionsWorkspace(
                  recommendationRepository: recommendationRepository,
                  decisionRepository: decisionRepository,
                  brokerRepository: brokerRepository,
                  orderRepository: orderRepository,
                  onOpenAccount: onOpenAccount,
                  onOpenTrades: onOpenOrders != null
                      ? () {
                          Navigator.of(context).pop();
                          onOpenOrders!();
                        }
                      : null,
                  clock: clock,
                ),
              ),
            ),
          );
        },
      ),
    );
  }
}
