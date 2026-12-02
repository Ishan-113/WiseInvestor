import 'package:material_ui/material_ui.dart';

import '../../../core/authentication/auth_service.dart';
import '../screens/broker_onboarding_screen.dart';

/// Gating widget that presents the optional [BrokerOnboardingScreen] upon successful
/// authentication if onboarding has not been completed or skipped.
class BrokerOnboardingGate extends StatelessWidget {
  const BrokerOnboardingGate({
    super.key,
    required this.authService,
    required this.environmentLabel,
    required this.builder,
  });

  final AuthService authService;
  final String environmentLabel;
  final WidgetBuilder builder;

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: authService,
      builder: (context, _) {
        if (authService.session.needsOnboarding) {
          return BrokerOnboardingScreen(
            authService: authService,
            environmentLabel: environmentLabel,
            onOnboardingFinished: () => authService.completeOnboarding(),
          );
        }
        return builder(context);
      },
    );
  }
}
