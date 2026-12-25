import 'package:material_ui/material_ui.dart';

import '../../../core/authentication/auth_service.dart';
import '../../../core/network/api_client.dart';
import '../../../core/network/api_exception.dart';
import '../../../core/organizations/organization_context_controller.dart';
import '../account/screens/subscription_screen.dart';
import '../recommendations/screens/strategy_preferences.dart';
import '../recommendations/data/api_recommendation_repository.dart';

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

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: organizationContext,
      builder: (context, _) {
        final membership = activeSignupMembership(
          authService,
          organizationContext,
        );
        if (membership == null) return builder(context);
        if (membership['signup_plan_required'] != true) return builder(context);

        final slug = membership['organization_slug'] as String;
        return SubscriptionScreen(
          key: ValueKey('signup-plan-$slug'),
          organizationName: membership['organization_name']?.toString(),
          onSignOut: onSignOut ?? authService.logout,
          onSelectTier: (tier) =>
              saveSignupTier(authService, apiClient, slug, tier),
          onCheckout: (tier, create) =>
              signupCheckout(authService, apiClient, slug, tier, create),
          onHistory: () => signupPaymentHistory(apiClient, slug),
        );
      },
    );
  }
}

Map<String, dynamic>? activeSignupMembership(
  AuthService authService,
  OrganizationContextController? organizationContext,
) {
  final raw = authService.session.user?['organizations'];
  if (raw is! List) return null;
  final memberships = raw.whereType<Map<String, dynamic>>().where(
    (entry) =>
        entry['organization_slug'] is String &&
        (entry['organization_slug'] as String).isNotEmpty,
  );
  Map<String, dynamic>? fallback;

  for (final membership in memberships) {
    if (membership['organization_slug'] == organizationContext?.selectedSlug) {
      return membership;
    }
    if (fallback == null || membership['is_default'] == true) {
      fallback = membership;
    }
  }
  return fallback;
}

/// Third step, reached only after subscription and broker onboarding.
class StrategyOnboardingGate extends StatelessWidget {
  const StrategyOnboardingGate({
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

  @override
  Widget build(BuildContext context) {
    final membership = activeSignupMembership(authService, organizationContext);
    if (membership?['strategy_onboarding_required'] != true ||
        (membership?['broker_onboarding_skipped'] == true &&
            membership?['strategy_broker_required'] == true) ||
        apiClient == null)
      return builder(context);
    final slug = membership!['organization_slug'] as String;
    final repo = ApiRecommendationRepository(
      apiClient: apiClient!,
      organizationIdProvider: () =>
          (membership['organization_id'] as num?)?.toInt(),
    );
    final generation = authService.sessionGeneration;
    Future<Map<String, dynamic>> load() async {
      final data = await repo.strategyPreferences();
      if (data['broker_required'] == true &&
          authService.isAuthenticated &&
          authService.sessionGeneration == generation) {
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
                    {...row, 'strategy_broker_required': true}
                  else
                    row,
              ],
            },
          ),
        );
      }
      return data;
    }

    void completed() {
      if (!authService.isAuthenticated ||
          authService.sessionGeneration != generation ||
          activeSignupMembership(
                authService,
                organizationContext,
              )?['organization_slug'] !=
              slug)
        return;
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
                  {
                    ...row,
                    'strategy_onboarding_required': false,
                    'strategy_onboarding_completed': true,
                    'strategy_broker_required': false,
                  }
                else
                  row,
            ],
          },
        ),
      );
    }

    return Scaffold(
      backgroundColor: const Color(0xff1e1f22),
      body: SafeArea(
        child: StrategyPreferencesPicker(
          key: ValueKey('strategy-$slug'),
          organizationName: membership['organization_name']?.toString(),
          load: load,
          save: repo.saveStrategyPreferences,
          onSaved: completed,
          onAlreadyCompleted: completed,
          onExit: onSignOut ?? authService.logout,
          exitLabel: 'Sign out',
        ),
      ),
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
  final isDemoPayment = tier != 'FREE';
  final response = await client.post(
    isDemoPayment
        ? '/subscriptions/signup-plan/demo-payment/'
        : '/subscriptions/signup-plan/',
    body: {
      'organization_slug': organizationSlug,
      'tier': tier,
      if (isDemoPayment) 'confirmed': true,
    },
  );
  if (authService.sessionGeneration != generation ||
      !authService.isAuthenticated) {
    throw const ApiException(
      message: 'Your session changed. Sign in again to continue.',
    );
  }
  if (response is! Map ||
      response['tier'] != tier ||
      (isDemoPayment &&
          (response['demo'] != true ||
              response['status'] != 'DEMO_COMPLETED'))) {
    throw const ApiException(
      message: 'Could not confirm your plan. Please try again.',
    );
  }

  applySignupTier(
    authService,
    organizationSlug,
    tier,
    Map<String, dynamic>.from(response),
  );
}

Future<List<dynamic>> signupPaymentHistory(
  ApiClient? client,
  String slug,
) async {
  if (client == null)
    throw const ApiException(message: 'Payment service unavailable.');
  final response = await client.get(
    '/subscriptions/signup-plan/payments/',
    queryParameters: {'organization_slug': slug},
  );
  if (response is! List)
    throw const ApiException(message: 'Could not load payment history.');
  return response;
}

Future<Map<String, dynamic>> signupCheckout(
  AuthService authService,
  ApiClient? client,
  String slug,
  String tier,
  bool create,
) async {
  if (client == null)
    throw const ApiException(message: 'Payment service unavailable.');
  final generation = authService.sessionGeneration;
  final data = {'organization_slug': slug, 'tier': tier};
  final response = create
      ? await client.post('/subscriptions/signup-plan/checkout/', body: data)
      : await client.get(
          '/subscriptions/signup-plan/checkout/',
          queryParameters: data,
        );
  if (authService.sessionGeneration != generation ||
      !authService.isAuthenticated ||
      response is! Map) {
    throw const ApiException(
      message: 'Session or payment status changed. Sign in again.',
    );
  }
  var result = Map<String, dynamic>.from(response);
  if (!create &&
      result['status'] == 'PENDING' &&
      (result['mode'] == 'RAZORPAY_TEST' ||
          result['mode'] == 'RAZORPAY_LIVE') &&
      (result['checkout_url']?.toString().isNotEmpty ?? false)) {
    final verified = await client.post(
      '/subscriptions/signup-plan/checkout/',
      body: {...data, 'check': true},
    );
    if (authService.sessionGeneration != generation ||
        !authService.isAuthenticated ||
        verified is! Map) {
      throw const ApiException(
        message: 'Session changed while checking payment.',
      );
    }
    result = Map<String, dynamic>.from(verified);
  }
  if (!create &&
      result['status'] == 'CAPTURED' &&
      result['tier'] == tier &&
      result['current_tier'] == tier) {
    applySignupTier(authService, slug, tier, result);
  }
  return result;
}

void applySignupTier(
  AuthService authService,
  String organizationSlug,
  String tier,
  Map<String, dynamic> response,
) {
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
                'strategy_onboarding_required':
                    response['strategy_onboarding_required'] == true,
                'strategy_broker_required':
                    response['strategy_broker_required'] == true,
                if (response.containsKey('broker_onboarding_skipped'))
                  'broker_onboarding_skipped':
                      response['broker_onboarding_skipped'] == true,
              }
            else
              membership,
        ],
      },
    ),
  );
}
