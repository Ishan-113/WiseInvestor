import 'package:material_ui/material_ui.dart';

import '../../../core/authentication/auth_service.dart';
import '../../../core/config/app_environment.dart';
import '../../../core/network/api_client.dart';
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
import '../shared/broker_onboarding_gate.dart';
import 'user_routes.dart';

class UserRouter {
  UserRouter({
    required this.config,
    AuthService? authService,
    this.apiClient,
    InformationRepository? informationRepository,
  }) : authService = authService ?? AuthService(),
       informationRepository =
           informationRepository ??
           (apiClient == null
               ? null
               : ApiInformationRepository(apiClient: apiClient));

  final AppConfig config;
  final AuthService authService;
  final ApiClient? apiClient;
  final InformationRepository? informationRepository;

  Uri get _imageBaseUri => Uri.parse(config.apiBaseUrl);

  Route<dynamic> onGenerateRoute(RouteSettings settings) {
    final environmentLabel = config.environment.name;

    Widget buildLogin(BuildContext _) => UserLoginScreen(
      authService: authService,
      environmentLabel: environmentLabel,
    );

    return switch (settings.name) {
      UserRoutes.home || UserRoutes.login => _gatedRoute(settings, buildLogin),
      UserRoutes.register => _gatedRoute(
        settings,
        (_) => UserRegistrationScreen(
          authService: authService,
          environmentLabel: environmentLabel,
        ),
      ),
      UserRoutes.registerOtp => _gatedRoute(
        settings,
        (_) => UserRegistrationOtpScreen(
          authService: authService,
          environmentLabel: environmentLabel,
          email: emailFrom(settings.arguments) ?? '',
        ),
      ),
      UserRoutes.loginOtp => _gatedRoute(
        settings,
        (_) => UserLoginOtpScreen(
          authService: authService,
          environmentLabel: environmentLabel,
          initialEmail: emailFrom(settings.arguments) ?? '',
        ),
      ),
      UserRoutes.passwordRecovery => _gatedRoute(
        settings,
        (_) => UserPasswordRecoveryScreen(
          authService: authService,
          environmentLabel: environmentLabel,
          initialEmail: emailFrom(settings.arguments) ?? '',
        ),
      ),
      UserRoutes.informationHub => _publicRoute(
        settings,
        (_) => InformationHubScreen(
          repository: informationRepository,
          imageBaseUri: _imageBaseUri,
        ),
      ),
      UserRoutes.informationPage => _publicRoute(settings, (_) {
        final arguments = _informationPageArguments(settings.arguments);
        if (arguments == null) {
          return const InformationUnavailableScreen(
            title: 'Information page',
            description: 'A valid information page was not selected.',
          );
        }
        return InformationPageScreen(
          slug: arguments.slug,
          title: arguments.title,
          repository: informationRepository,
          imageBaseUri: _imageBaseUri,
        );
      }),
      UserRoutes.informationFaqs => _publicRoute(
        settings,
        (_) => InformationFaqScreen(repository: informationRepository),
      ),
      UserRoutes.informationAnnouncements => _publicRoute(
        settings,
        (_) =>
            InformationAnnouncementsScreen(repository: informationRepository),
      ),
      UserRoutes.informationAnnouncementDetail => _publicRoute(settings, (_) {
        final announcement = settings.arguments;
        if (announcement is! PublicAnnouncement) {
          return const InformationUnavailableScreen(
            title: 'Announcement',
            description: 'This announcement is not available.',
          );
        }
        return InformationAnnouncementDetailScreen(
          announcement: announcement,
          imageBaseUri: _imageBaseUri,
        );
      }),
      UserRoutes.informationRiskDisclosure => _publicRoute(
        settings,
        (_) =>
            InformationRiskDisclosureScreen(repository: informationRepository),
      ),
      _ => onUnknownRoute(settings),
    };
  }

  Route<dynamic> _publicRoute(RouteSettings settings, WidgetBuilder builder) {
    return MaterialPageRoute<void>(settings: settings, builder: builder);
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
    return MaterialPageRoute<void>(
      settings: settings,
      builder: (_) => AuthGate(
        authService: authService,
        builder: (_) => BrokerOnboardingGate(
          authService: authService,
          environmentLabel: environmentLabel,
          apiClient: apiClient,
          builder: (_) => UserHomeScreen(
            authService: authService,
            environmentLabel: environmentLabel,
            apiClient: apiClient,
          ),
        ),
        restoringBuilder: (_) => RestoringSessionScreen(
          appBarTitle: config.appTitle,
          environmentLabel: environmentLabel,
          icon: Icons.trending_up_outlined,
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
