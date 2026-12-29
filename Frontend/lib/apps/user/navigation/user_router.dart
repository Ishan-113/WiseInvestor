import 'package:material_ui/material_ui.dart';

import '../../../shared/components/display/intuvane_brand.dart';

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
import 'tenant_entry.dart';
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
    final path = settings.name ?? '/';
    final tenantMatch = RegExp(r'^/p/([a-zA-Z0-9_-]+)/(.+?)/?$')
        .firstMatch(path);
    if (tenantMatch != null) {
      return _tenantRoute(
        settings,
        tenantMatch.group(1)!,
        '/${tenantMatch.group(2)!}',
      );
    }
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
      UserRoutes.login => _gatedRoute(settings, buildLogin),
      UserRoutes.home || UserRoutes.forOrganizations => _publicRoute(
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
      UserRoutes.register => _publicRoute(
        settings,
        (_) => UserRegistrationScreen(
          authService: authService,
          environmentLabel: environmentLabel,
          organizationContext: organizationContext,
        ),
      ),
      UserRoutes.registerOtp => _publicRoute(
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

  Route<dynamic> _tenantRoute(
    RouteSettings settings,
    String slug,
    String route,
  ) {
    final args = settings.arguments;
    // The announcement card already has public content from the chosen org.
    // Do not require a second organization fetch to open its detail.
    final selectedOrg = organizationContext.selectedOrganization;
    if (route == UserRoutes.informationAnnouncementDetail &&
        args is PublicAnnouncement &&
        selectedOrg != null &&
        selectedOrg.slug == slug) {
      return _publicRoute(
        settings,
        (_) => InformationAnnouncementDetailScreen(
          announcement: args,
          imageBaseUri: _imageBaseUri,
          organization: selectedOrg,
        ),
      );
    }
    final authRoute = [
      UserRoutes.login,
      UserRoutes.register,
      UserRoutes.registerOtp,
      UserRoutes.loginOtp,
      UserRoutes.passwordRecovery,
    ].contains(route);
    if (authRoute &&
        authService.tenantScope != null &&
        authService.tenantScope != slug) {
      // A different explicit portal has its own bootstrap and storage namespace.
      // Never move credentials between them merely via in-app navigation.
      return _publicRoute(
        settings,
        (_) => Scaffold(
          body: Center(
            child: Text(
              'Open $slug in a separate browser tab to sign in independently.',
            ),
          ),
        ),
      );
    }
    final service = apiClient == null
        ? organizationContext.apiService
        : OrganizationApiService(apiClient: apiClient!);
    return _publicRoute(
      settings,
      (_) => TenantEntry(
        slug: slug,
        service: service,
        authService: authService,
        organizationContext: organizationContext,
        selectForAuth: authRoute,
        builder: (context, org) {
          final environment = config.environment.name;
          Widget login(BuildContext _) => UserLoginScreen(
            authService: authService,
            environmentLabel: environment,
            lockedOrganization: org,
            organizationContext: organizationContext,
            informationRepository: informationRepository,
            imageBaseUri: _imageBaseUri,
          );
          if (route == '/landing')
            return UserLandingScreen(
              organization: org,
              imageBaseUri: _imageBaseUri,
            );
          if (route == UserRoutes.login) return _gate(login, tenant: org);
          // Create account is a public action even if a prior same-tenant
          // session is present. Keep that session unless a new OTP succeeds.
          if (route == UserRoutes.register) {
            Widget registration(BuildContext _) => UserRegistrationScreen(
              authService: authService,
              environmentLabel: environment,
              lockedOrganization: org,
              organizationContext: organizationContext,
            );
            return authService.isAuthenticated &&
                    !sessionBelongsTo(authService, slug)
                ? _gate(registration, tenant: org)
                : registration(context);
          }
          if (route == UserRoutes.registerOtp) {
            final email = emailFrom(args);
            if (email == null || email.isEmpty)
              return _gate(login, tenant: org);
            Widget verification(BuildContext _) => UserRegistrationOtpScreen(
              authService: authService,
              environmentLabel: environment,
              email: email,
              lockedOrganization: org,
              organizationContext: organizationContext,
            );
            return authService.isAuthenticated &&
                    !sessionBelongsTo(authService, slug)
                ? _gate(verification, tenant: org)
                : verification(context);
          }
          if (route == UserRoutes.loginOtp) {
            if (args
                    is! ({
                      String email,
                      String challenge,
                      String? organizationSlug,
                    }) ||
                args.organizationSlug != slug)
              return _gate(login, tenant: org);
            return _gate(
              (_) => UserLoginOtpScreen(
                authService: authService,
                email: args.email,
                challenge: args.challenge,
                organizationSlug: slug,
                lockedOrganization: org,
                organizationContext: organizationContext,
              ),
              tenant: org,
            );
          }
          if (route == UserRoutes.passwordRecovery)
            return _gate(
              (_) => UserPasswordRecoveryScreen(
                authService: authService,
                environmentLabel: environment,
                initialEmail: emailFrom(args) ?? '',
                lockedOrganization: org,
                organizationContext: organizationContext,
              ),
              tenant: org,
            );
          if (route.startsWith('${UserRoutes.informationPage}/')) {
            final page = route.substring(UserRoutes.informationPage.length + 1);
            return InformationPageScreen(
              slug: page,
              title: informationPageTitle(page),
              repository: informationRepository,
              organization: org,
              imageBaseUri: _imageBaseUri,
              allowOrganizationChange: false,
            );
          }
          if (route == UserRoutes.informationFaqs)
            return InformationFaqScreen(
              repository: informationRepository,
              organization: org,
              allowOrganizationChange: false,
            );
          if (route == UserRoutes.informationAnnouncements)
            return InformationAnnouncementsScreen(
              repository: informationRepository,
              organization: org,
              allowOrganizationChange: false,
            );
          if (route == UserRoutes.informationRiskDisclosure)
            return InformationRiskDisclosureScreen(
              repository: informationRepository,
              organization: org,
              allowOrganizationChange: false,
            );
          if (route == UserRoutes.informationHub)
            return InformationHubScreen(
              repository: informationRepository,
              imageBaseUri: _imageBaseUri,
              organization: org,
              allowOrganizationChange: false,
            );
          if (route == UserRoutes.informationAnnouncementDetail &&
              args is PublicAnnouncement) {
            return InformationAnnouncementDetailScreen(
              announcement: args,
              imageBaseUri: _imageBaseUri,
              organization: org,
            );
          }
          return const InformationUnavailableScreen(
            title: 'Page unavailable',
            description: 'This page is not available.',
          );
        },
      ),
    );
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
    return MaterialPageRoute<void>(
      settings: settings,
      builder: (_) => _gate(unauthenticatedBuilder),
    );
  }

  Future<void> _signOutToLanding(
    BuildContext context,
    OrganizationSummary? tenant,
  ) async {
    final navigator = Navigator.of(context);
    final slug = organizationContext.selectedSlug ?? tenant?.slug;
    final destination = slug == null
        ? UserRoutes.login
        : UserRoutes.tenant(slug, UserRoutes.home);
    try {
      await authService.logout();
    } finally {
      if (navigator.mounted && !authService.isAuthenticated) {
        navigator.pushNamedAndRemoveUntil(destination, (_) => false);
      }
    }
  }

  Widget _gate(
    WidgetBuilder unauthenticatedBuilder, {
    OrganizationSummary? tenant,
  }) {
    final environmentLabel = config.environment.name;
    return AuthGate(
      authService: authService,
      builder: (gateContext) {
        // During the OTP pop animation both routes receive the same login.
        // Only a route still in the stack should start authenticated requests.
        if (ModalRoute.of(gateContext)?.isActive == false) {
          return const SizedBox.shrink();
        }
        return tenant != null && !sessionBelongsTo(authService, tenant.slug)
            ? Scaffold(
                body: Center(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Text('Sign out before accessing ${tenant.name}.'),
                      FilledButton(
                        onPressed: authService.clearSession,
                        child: const Text('Sign out'),
                      ),
                    ],
                  ),
                ),
              )
            : SignupPlanGate(
                authService: authService,
                apiClient: apiClient,
                organizationContext: organizationContext,
                onSignOut: () => _signOutToLanding(gateContext, tenant),
                builder: (_) => BrokerOnboardingGate(
                  authService: authService,
                  environmentLabel: environmentLabel,
                  apiClient: apiClient,
                  organizationContext: organizationContext,
                  onSignOut: () => _signOutToLanding(gateContext, tenant),
                  builder: (_) => StrategyOnboardingGate(
                    authService: authService,
                    apiClient: apiClient,
                    organizationContext: organizationContext,
                    onSignOut: () => _signOutToLanding(gateContext, tenant),
                    builder: (_) => UserHomeScreen(
                      authService: authService,
                      environmentLabel: environmentLabel,
                      apiClient: apiClient,
                      organizationContext: organizationContext,
                      onSignOut: () => _signOutToLanding(gateContext, tenant),
                    ),
                  ),
                ),
              );
      },
      restoringBuilder: (_) => RestoringSessionScreen(
        appBarTitle: tenant?.name ?? config.appTitle,
        showPlatformMark: tenant == null,
        environmentLabel: environmentLabel,
        icon: Icons.trending_up_outlined,
        isRetrying: authService.isRestoringSession,
        errorMessage: authService.restoreErrorMessage,
        onRetry: authService.restoreSession,
        onSignOut: authService.clearSession,
      ),
      unauthenticatedBuilder: unauthenticatedBuilder,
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
        appBar: AppBar(title: const IntuvaneBrandTitle()),
        body: Center(
          child: Text('Route not found in User App: ${settings.name ?? ''}'),
        ),
      ),
    );
  }
}
