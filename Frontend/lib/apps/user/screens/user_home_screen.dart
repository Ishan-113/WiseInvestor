import 'package:material_ui/material_ui.dart';

import '../../../core/authentication/auth_service.dart';
import '../../../core/authentication/auth_session.dart';
import '../../../core/network/api_client.dart';
import '../../../shared/themes/app_spacing.dart';
import '../account/data/api_user_profile_repository.dart';
import '../dashboard/data/mock_user_dashboard_repository.dart';
import '../dashboard/widgets/dashboard_header.dart';
import '../dashboard/widgets/user_dashboard_scaffold.dart';
import '../markets/data/market_repository.dart';
import '../notifications/data/notification_repository.dart';
import '../portfolio/data/broker_portfolio_repository.dart';
import '../recommendations/data/recommendation_repository.dart';
import '../recommendations/data/suggestion_decision_repository.dart';
import '../shared/broker_boundary.dart';
import '../trading/data/order_repository.dart';
import '../watchlist/data/watchlist_repository.dart';

/// Authenticated User Dashboard & Investment Summary screen.
class UserHomeScreen extends StatelessWidget {
  const UserHomeScreen({
    super.key,
    required this.environmentLabel,
    this.authService,
    this.apiClient,
    this.repository,
    this.marketRepository,
    this.watchlistRepository,
    this.orderRepository,
    this.recommendationRepository,
    this.decisionRepository,
    this.notificationRepository,
    this.brokerGateway,
    this.brokerRepository,
    this.portfolioRepository,
    this.userProfileRepository,
    this.clock,
  });

  final String environmentLabel;
  final AuthService? authService;
  final ApiClient? apiClient;
  final UserDashboardRepository? repository;
  final MarketRepository? marketRepository;
  final WatchlistRepository? watchlistRepository;
  final OrderRepository? orderRepository;
  final RecommendationRepository? recommendationRepository;
  final SuggestionDecisionRepository? decisionRepository;
  final NotificationRepository? notificationRepository;
  final BrokerGateway? brokerGateway;
  final BrokerConnectionRepository? brokerRepository;
  final BrokerPortfolioRepository? portfolioRepository;
  final UserProfileRepository? userProfileRepository;
  final DateTime Function()? clock;

  @override
  Widget build(BuildContext context) {
    final auth = authService;
    if (auth == null) {
      return _buildDashboard(session: null);
    }

    return ListenableBuilder(
      listenable: auth,
      builder: (context, _) => _buildDashboard(session: auth.session),
    );
  }

  Widget _buildDashboard({required AuthSession? session}) {
    final profile = UserDisplayProfile.fromSession(session);
    final actions = authService == null
        ? null
        : <Widget>[
            Padding(
              padding: const EdgeInsets.only(right: AppSpacing.s8),
              child: Semantics(
                button: true,
                label: 'Sign out of the User app',
                child: TextButton.icon(
                  onPressed: () => authService!.logout(),
                  icon: const Icon(Icons.logout_outlined, size: 18),
                  label: const Text('Sign out'),
                ),
              ),
            ),
          ];

    return UserDashboardScaffold(
      profile: profile,
      environmentLabel: environmentLabel,
      authService: authService,
      apiClient: apiClient,
      repository: repository,
      marketRepository: marketRepository,
      watchlistRepository: watchlistRepository,
      orderRepository: orderRepository,
      recommendationRepository: recommendationRepository,
      decisionRepository: decisionRepository,
      notificationRepository: notificationRepository,
      brokerGateway: brokerGateway,
      brokerRepository: brokerRepository,
      portfolioRepository: portfolioRepository,
      userProfileRepository: userProfileRepository,
      clock: clock,
      appBarActions: actions,
    );
  }
}
