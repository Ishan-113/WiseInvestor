import 'package:material_ui/material_ui.dart';

import '../../../core/authentication/auth_service.dart';
import '../../../core/network/api_client.dart';
import '../../../core/network/api_exception.dart';
import '../../../core/organizations/organization_context_controller.dart';
import '../screens/broker_onboarding_screen.dart';
import 'broker_boundary.dart';
import 'signup_plan_gate.dart';

/// Require a verified broker for first-time paid strategy onboarding.
/// Free access keeps the existing optional broker setup.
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
        final paidTier = const {
          'SILVER',
          'GOLD',
          'PLATINUM',
        }.contains(membership?['signup_plan_tier']);
        final requiredBroker =
            paidTier &&
            membership?['strategy_onboarding_required'] == true &&
            membership?['strategy_broker_required'] == true;
        if ((requiredBroker &&
                membership?['broker_onboarding_skipped'] != true) ||
            (!paidTier && authService.session.needsOnboarding)) {
          final slug = membership?['organization_slug'];
          final generation = authService.sessionGeneration;
          return BrokerOnboardingScreen(
            authService: authService,
            environmentLabel: environmentLabel,
            apiClient: apiClient,
            brokerRepository: brokerRepository,
            organizationContext: organizationContext,
            requiredConnection: requiredBroker,
            onSkipPaid: requiredBroker && slug is String
                ? () async {
                    final result = await apiClient?.post(
                      '/subscriptions/signup-plan/skip-broker/',
                      body: {'organization_slug': slug},
                    );
                    if (result is! Map ||
                        result['broker_onboarding_skipped'] != true ||
                        result['tier'] != membership?['signup_plan_tier'] ||
                        !authService.isAuthenticated ||
                        authService.sessionGeneration != generation ||
                        activeSignupMembership(
                              authService,
                              organizationContext,
                            )?['organization_slug'] !=
                            slug) {
                      throw const ApiException(
                        message: 'Could not save your choice. Try again.',
                      );
                    }
                    applySignupTier(
                      authService,
                      slug,
                      result['tier'] as String,
                      Map<String, dynamic>.from(result),
                    );
                  }
                : null,
            onSignOut: onSignOut,
            onOnboardingFinished: () {
              if (requiredBroker) {
                if (!authService.isAuthenticated ||
                    authService.sessionGeneration != generation ||
                    activeSignupMembership(
                          authService,
                          organizationContext,
                        )?['organization_slug'] !=
                        slug) {
                  return;
                }
                final session = authService.session;
                final profile = session.user!;
                authService.updateSession(
                  session.copyWith(
                    user: {
                      ...profile,
                      'organizations': [
                        for (final row in profile['organizations'] as List)
                          if (row is Map<String, dynamic> &&
                              row['organization_slug'] == slug)
                            {...row, 'strategy_broker_required': false}
                          else
                            row,
                      ],
                    },
                  ),
                );
              }
              authService.completeOnboarding();
            },
          );
        }
        return builder(context);
      },
    );
  }
}
