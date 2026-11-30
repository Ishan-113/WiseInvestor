import '../authentication/auth_service.dart';
import '../config/app_environment.dart';
import '../network/api_client.dart';

class AppBootstrap {
  const AppBootstrap({
    required this.config,
    required this.authService,
    required this.apiClient,
  });

  factory AppBootstrap.initialize({
    required AppFlavor flavor,
    AppConfig? configOverride,
  }) {
    final config = configOverride ?? AppConfig.fromEnvironment(flavor: flavor);
    final authService = AuthService();
    final apiClient = ApiClient(
      config: config,
      authService: authService,
    );

    return AppBootstrap(
      config: config,
      authService: authService,
      apiClient: apiClient,
    );
  }

  final AppConfig config;
  final AuthService authService;
  final ApiClient apiClient;
}
