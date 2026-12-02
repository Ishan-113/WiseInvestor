import 'package:material_ui/material_ui.dart';

import '../../../core/authentication/auth_service.dart';
import '../../../core/authentication/auth_session.dart';
import '../../../shared/themes/app_spacing.dart';
import '../dashboard/data/mock_user_dashboard_repository.dart';
import '../dashboard/widgets/dashboard_header.dart';
import '../dashboard/widgets/user_dashboard_scaffold.dart';
import '../portfolio/data/broker_portfolio_repository.dart';
import '../shared/broker_boundary.dart';

/// Authenticated User Dashboard & Investment Summary screen.
class UserHomeScreen extends StatelessWidget {
  const UserHomeScreen({
    super.key,
    required this.environmentLabel,
    this.authService,
    this.repository,
    this.brokerRepository,
    this.portfolioRepository,
    this.clock,
  });

  final String environmentLabel;
  final AuthService? authService;
  final UserDashboardRepository? repository;
  final BrokerConnectionRepository? brokerRepository;
  final BrokerPortfolioRepository? portfolioRepository;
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
      repository: repository,
      brokerRepository: brokerRepository,
      portfolioRepository: portfolioRepository,
      clock: clock,
      appBarActions: actions,
    );
  }
}
