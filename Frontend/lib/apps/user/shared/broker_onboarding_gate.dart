import 'package:material_ui/material_ui.dart';

import '../../../core/authentication/auth_service.dart';
import '../../../core/network/api_client.dart';
import '../../../core/organizations/organization_context_controller.dart';
import '../screens/broker_onboarding_screen.dart';
import 'broker_boundary.dart';
import 'signup_plan_gate.dart';

/// Gating widget that presents the optional [BrokerOnboardingScreen] upon successful
/// authentication if onboarding has not been completed or skipped.
class BrokerOnboardingGate extends StatelessWidget {
  const BrokerOnboardingGate({
    super.key,
    required this.authService,
    required this.environmentLabel,
    required this.builder,
    this.apiClient,
    this.brokerRepository,
    this.organizationContext,
    this.onSignOut,
  });

  final AuthService authService;
  final String environmentLabel;
  final WidgetBuilder builder;
  final ApiClient? apiClient;
  final BrokerConnectionRepository? brokerRepository;
  final OrganizationContextController? organizationContext;
  final Future<void> Function()? onSignOut;

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: authService,
      builder: (context, _) {
        final membership = activeSignupMembership(
          authService,
          organizationContext,
        );
        // Paid subscriptions open the workspace; broker setup is optional.
        final paidTier = const {
          'SILVER',
          'GOLD',
          'PLATINUM',
        }.contains(membership?['signup_plan_tier']);
        if (!paidTier && authService.session.needsOnboarding) {
          return BrokerOnboardingScreen(
            authService: authService,
            environmentLabel: environmentLabel,
            apiClient: apiClient,
            brokerRepository: brokerRepository,
            organizationContext: organizationContext,
            onSignOut: onSignOut,
            onOnboardingFinished: authService.completeOnboarding,
          );
        }
        return builder(context);
      },
    );
  }
}
