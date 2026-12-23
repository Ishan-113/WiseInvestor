import 'package:material_ui/material_ui.dart';

import '../../../core/authentication/auth_service.dart';
import '../../../core/config/app_environment.dart';
import '../../../core/network/api_client.dart';
import '../../../core/organizations/organization_api_service.dart';
import '../../../core/organizations/organization_context_controller.dart';
import '../../../core/organizations/organization_model.dart';
import '../../../shared/authentication/authentication.dart';
import '../information/data/api_information_repository.dart';
import '../information/data/information_repository.dart';
import '../information/models/information_models.dart';
import '../information/screens/information_announcement_detail_screen.dart';
import '../information/screens/information_announcements_screen.dart';
import '../information/screens/information_faq_screen.dart';
import '../information/screens/information_hub_screen.dart';
import '../information/screens/information_page_catalog.dart';
import '../information/screens/information_page_screen.dart';
import '../information/screens/information_risk_disclosure_screen.dart';
import '../information/widgets/information_screen_widgets.dart';
import '../screens/auth/user_login_otp_screen.dart';
import '../screens/auth/user_login_screen.dart';
import '../screens/auth/user_password_recovery_screen.dart';
import '../screens/auth/user_registration_otp_screen.dart';
import '../screens/auth/user_registration_screen.dart';
import '../screens/user_home_screen.dart';
import '../screens/user_landing_screen.dart';
import '../screens/organization_landing_screen.dart';
import '../shared/broker_onboarding_gate.dart';
import '../shared/signup_plan_gate.dart';
import 'user_routes.dart';

class UserRouter {
  UserRouter({
    required this.config,
    AuthService? authService,
    this.apiClient,
    InformationRepository? informationRepository,
    OrganizationContextController? organizationContext,
  }) : authService = authService ?? AuthService(),
       informationRepository =
           informationRepository ??
           (apiClient == null
               ? null
               : ApiInformationRepository(apiClient: apiClient)),
       organizationContext =
           organizationContext ??
           OrganizationContextController(
             apiService: apiClient == null
                 ? null
                 : OrganizationApiService(apiClient: apiClient),
           ) {
    this.organizationContext.syncFromAuthenticatedSession(
      this.authService.session,
    );
  }

  final AppConfig config;
  final AuthService authService;
  final ApiClient? apiClient;
  final InformationRepository? informationRepository;
  final OrganizationContextController organizationContext;

  Uri get _imageBaseUri => Uri.parse(config.apiBaseUrl);

  Route<dynamic> onGenerateRoute(RouteSettings settings) {
    final environmentLabel = config.environment.name;
    final args = settings.arguments;
    final platformInfo = args is Map && args['platform'] == true;
    final publicRepository = platformInfo
        ? (apiClient == null
              ? null
              : ApiInformationRepository(
                  apiClient: apiClient!,
                  platformScope: true,
                ))
        : informationRepository;

    Widget buildLogin(BuildContext _) => UserLoginScreen(
      authService: authService,
      environmentLabel: environmentLabel,
      organizationContext: organizationContext,
      informationRepository: informationRepository,
      imageBaseUri: _imageBaseUri,
    );

    return switch (settings.name) {
      UserRoutes.home => _gatedRoute(
        settings,
        (_) => const UserLandingScreen(),
      ),
      UserRoutes.login => _gatedRoute(settings, buildLogin),
      UserRoutes.forOrganizations => _publicRoute(
        settings,
        (_) => OrganizationLandingScreen(
          submit: (details) async {
            final client = apiClient;
            if (client == null) throw StateError('Enquiry service unavailable');
            final result = await client.post(
              '/organizations/enquiries/',
              body: details,
              includeAuth: false,
              allowAuthRetry: false,
            );
            if (result is! Map || result['received'] != true)
              throw StateError('Enquiry not confirmed');
          },
        ),
      ),
      UserRoutes.register => _gatedRoute(
        settings,
        (_) => UserRegistrationScreen(
          authService: authService,
          environmentLabel: environmentLabel,
          organizationContext: organizationContext,
        ),
      ),
      UserRoutes.registerOtp => _gatedRoute(
        settings,
        (_) => UserRegistrationOtpScreen(
          authService: authService,
          environmentLabel: environmentLabel,
          email: emailFrom(settings.arguments) ?? '',
          organizationContext: organizationContext,
        ),
      ),
      UserRoutes.guestPreview => _gatedRoute(settings, buildLogin),
      UserRoutes.loginOtp => _gatedRoute(settings, (context) {
        final arguments = settings.arguments;
        if (arguments
            is! ({String email, String challenge, String? organizationSlug})) {
          return buildLogin(context);
        }
        return UserLoginOtpScreen(
          authService: authService,
          email: arguments.email,
          challenge: arguments.challenge,
          organizationSlug: arguments.organizationSlug,
          organizationContext: organizationContext,
        );
      }),
      UserRoutes.passwordRecovery => _gatedRoute(
        settings,
        (_) => UserPasswordRecoveryScreen(
          authService: authService,
          environmentLabel: environmentLabel,
          initialEmail: emailFrom(settings.arguments) ?? '',
          organizationContext: organizationContext,
        ),
      ),
      UserRoutes.informationHub => _publicRoute(settings, (context) {
        final orgArg = _organizationFrom(settings.arguments);
        final allowChange = !authService.session.isAuthenticated;
        return InformationHubScreen(
          repository: informationRepository,
          imageBaseUri: _imageBaseUri,
          organizationContext: organizationContext,
          organization: orgArg,
          allowOrganizationChange: allowChange,
          onSelectOrganization: allowChange
              ? () => Navigator.of(context)
                    .pushNamedAndRemoveUntil(UserRoutes.login, (route) => false)
              : null,
        );
      }),
      UserRoutes.informationPage => _publicRoute(settings, (context) {
        final arguments = _informationPageArguments(settings.arguments);
        if (arguments == null) {
          return const InformationUnavailableScreen(
            title: 'Information page',
            description: 'A valid information page was not selected.',
          );
        }
        final allowChange = !authService.session.isAuthenticated;
        return InformationPageScreen(
          slug: arguments.slug,
          title: arguments.title,
          repository: publicRepository,
          platformScope: platformInfo,
          imageBaseUri: _imageBaseUri,
          organizationContext: platformInfo ? null : organizationContext,
          organization: arguments.organization,
          allowOrganizationChange: allowChange && !platformInfo,
          onSelectOrganization: allowChange && !platformInfo
              ? () => Navigator.of(context)
                    .pushNamedAndRemoveUntil(UserRoutes.login, (route) => false)
              : null,
        );
      }),
      UserRoutes.informationFaqs => _publicRoute(settings, (context) {
        final orgArg = _organizationFrom(settings.arguments);
        final allowChange = !authService.session.isAuthenticated;
        return InformationFaqScreen(
          repository: publicRepository,
          platformScope: platformInfo,
          organizationContext: platformInfo ? null : organizationContext,
          organization: orgArg,
          allowOrganizationChange: allowChange && !platformInfo,
          onSelectOrganization: allowChange && !platformInfo
              ? () => Navigator.of(context)
                    .pushNamedAndRemoveUntil(UserRoutes.login, (route) => false)
              : null,
        );
      }),
      UserRoutes.informationAnnouncements => _publicRoute(settings, (context) {
        final orgArg = _organizationFrom(settings.arguments);
        final allowChange = !authService.session.isAuthenticated;
        return InformationAnnouncementsScreen(
          repository: publicRepository,
          platformScope: platformInfo,
          organizationContext: platformInfo ? null : organizationContext,
          organization: orgArg,
          allowOrganizationChange: allowChange && !platformInfo,
          onSelectOrganization: allowChange && !platformInfo
              ? () => Navigator.of(context)
                    .pushNamedAndRemoveUntil(UserRoutes.login, (route) => false)
              : null,
        );
      }),
      UserRoutes.informationAnnouncementDetail => _publicRoute(settings, (_) {
        final announcement = platformInfo
            ? (args as Map)['announcement']
            : settings.arguments;
        if (announcement is! PublicAnnouncement) {
          return const InformationUnavailableScreen(
            title: 'Announcement',
            description: 'This announcement is not available.',
          );
        }
        return InformationAnnouncementDetailScreen(
          announcement: announcement,
          imageBaseUri: _imageBaseUri,
          organization: platformInfo
              ? null
              : organizationContext.selectedOrganization,
        );
      }),
      UserRoutes.informationRiskDisclosure => _publicRoute(settings, (context) {
        final orgArg = _organizationFrom(settings.arguments);
        final allowChange = !authService.session.isAuthenticated;
        return InformationRiskDisclosureScreen(
          repository: publicRepository,
          platformScope: platformInfo,
          organizationContext: platformInfo ? null : organizationContext,
          organization: orgArg,
          allowOrganizationChange: allowChange && !platformInfo,
          onSelectOrganization: allowChange && !platformInfo
              ? () => Navigator.of(context)
                    .pushNamedAndRemoveUntil(UserRoutes.login, (route) => false)
              : null,
        );
      }),
      _ => onUnknownRoute(settings),
    };
  }

  Route<dynamic> _publicRoute(RouteSettings settings, WidgetBuilder builder) {
    return MaterialPageRoute<void>(settings: settings, builder: builder);
  }

  OrganizationSummary? _organizationFrom(Object? arguments) {
    if (arguments is OrganizationSummary) return arguments;
    if (arguments is InformationPageRouteArguments) {
      return arguments.organization;
    }
    return null;
  }

  InformationPageRouteArguments? _informationPageArguments(Object? arguments) {
    if (arguments is InformationPageRouteArguments) return arguments;
    if (arguments is String && arguments.isNotEmpty) {
      return InformationPageRouteArguments(
        slug: arguments,
        title: informationPageTitle(arguments),
      );
    }
    if (arguments is Map) {
      final slug = arguments['slug']?.toString();
      if (slug != null && slug.isNotEmpty) {
        return InformationPageRouteArguments(
          slug: slug,
          title: arguments['title']?.toString() ?? informationPageTitle(slug),
          organization: arguments['organization'] is OrganizationSummary
              ? arguments['organization'] as OrganizationSummary
              : null,
        );
      }
    }
    return null;
  }

  Route<dynamic> _gatedRoute(
    RouteSettings settings,
    WidgetBuilder unauthenticatedBuilder,
  ) {
    final environmentLabel = config.environment.name;
    final args = settings.arguments;
    final platformInfo = args is Map && args['platform'] == true;
    final publicRepository = platformInfo
        ? (apiClient == null
              ? null
              : ApiInformationRepository(
                  apiClient: apiClient!,
                  platformScope: true,
                ))
        : informationRepository;
    return MaterialPageRoute<void>(
      settings: settings,
      builder: (_) => AuthGate(
        authService: authService,
        builder: (_) => SignupPlanGate(
          authService: authService,
          apiClient: apiClient,
          organizationContext: organizationContext,
          builder: (_) => BrokerOnboardingGate(
            authService: authService,
            environmentLabel: environmentLabel,
            apiClient: apiClient,
            organizationContext: organizationContext,
            builder: (_) => UserHomeScreen(
              authService: authService,
              environmentLabel: environmentLabel,
              apiClient: apiClient,
              organizationContext: organizationContext,
            ),
          ),
        ),
        restoringBuilder: (_) => RestoringSessionScreen(
          appBarTitle: config.appTitle,
          environmentLabel: environmentLabel,
          icon: Icons.trending_up_outlined,
          isRetrying: authService.isRestoringSession,
          errorMessage: authService.restoreErrorMessage,
          onRetry: authService.restoreSession,
          onSignOut: authService.clearSession,
        ),
        unauthenticatedBuilder: unauthenticatedBuilder,
      ),
    );
  }

  static String? emailFrom(Object? arguments) {
    if (arguments is String) return arguments;
    if (arguments is Map) return arguments['email']?.toString();
    return null;
  }

  Route<dynamic> onUnknownRoute(RouteSettings settings) {
    return MaterialPageRoute<void>(
      settings: settings,
      builder: (_) => Scaffold(
        appBar: AppBar(title: const Text('WiseInvestor')),
        body: Center(
          child: Text('Route not found in User App: ${settings.name ?? ''}'),
        ),
      ),
    );
  }
}
