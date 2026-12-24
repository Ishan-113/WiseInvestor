import 'package:material_ui/material_ui.dart';

import '../../../core/authentication/auth_service.dart';
import '../../../core/network/api_client.dart';
import '../../../core/network/api_exception.dart';
import '../../../core/organizations/organization_context_controller.dart';
import '../account/screens/subscription_screen.dart';

/// Resumes signup from the account's server-provided organization membership.
class SignupPlanGate extends StatelessWidget {
  const SignupPlanGate({
    super.key,
    required this.authService,
    required this.apiClient,
    required this.organizationContext,
    required this.builder,
    this.onSignOut,
  });

  final AuthService authService;
  final ApiClient? apiClient;
  final OrganizationContextController organizationContext;
  final WidgetBuilder builder;
  final Future<void> Function()? onSignOut;

  Map<String, dynamic>? _activeMembership() {
    final raw = authService.session.user?['organizations'];
    if (raw is! List) return null;
    final memberships = raw.whereType<Map<String, dynamic>>().where(
      (entry) =>
          entry['organization_slug'] is String &&
          (entry['organization_slug'] as String).isNotEmpty,
    );
    Map<String, dynamic>? fallback;

    for (final membership in memberships) {
      if (membership['organization_slug'] == organizationContext.selectedSlug) {
        return membership;
      }
      if (fallback == null || membership['is_default'] == true) {
        fallback = membership;
      }
    }
    return fallback;
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: organizationContext,
      builder: (context, _) {
        final membership = _activeMembership();
        if (membership == null || membership['signup_plan_required'] != true) {
          return builder(context);
        }

        final slug = membership['organization_slug'] as String;
        return SubscriptionScreen(
          key: ValueKey('signup-plan-$slug'),
          organizationName: membership['organization_name']?.toString(),
          onSignOut: onSignOut ?? authService.logout,
          onSelectTier: (tier) =>
              saveSignupTier(authService, apiClient, slug, tier),
        );
      },
    );
  }
}

Future<void> saveSignupTier(
  AuthService authService,
  ApiClient? client,
  String organizationSlug,
  String tier,
) async {
  if (client == null) {
    throw const ApiException(
      message:
          'The subscription service is not available. Sign in again to retry.',
    );
  }
  final generation = authService.sessionGeneration;
  final response = await client.post(
    '/subscriptions/signup-plan/',
    body: {'organization_slug': organizationSlug, 'tier': tier},
  );
  if (authService.sessionGeneration != generation ||
      !authService.isAuthenticated) {
    return;
  }
  if (response is! Map || response['tier'] != tier) {
    throw const ApiException(
      message: 'Could not confirm your plan. Please try again.',
    );
  }

  final session = authService.session;
  final profile = session.user!;
  final memberships = profile['organizations'] as List;
  authService.updateSession(
    session.copyWith(
      user: {
        ...profile,
        'organizations': [
          for (final membership in memberships)
            if (membership is Map<String, dynamic> &&
                membership['organization_slug'] == organizationSlug)
              {
                ...membership,
                'signup_plan_required': false,
                'signup_plan_tier': tier,
              }
            else
              membership,
        ],
      },
    ),
  );
}
