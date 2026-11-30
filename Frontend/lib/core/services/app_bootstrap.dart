import 'package:http/http.dart' as http;

import '../authentication/auth_api_service.dart';
import '../authentication/auth_service.dart';
import '../config/app_environment.dart';
import '../network/api_client.dart';
import '../storage/secure_storage_service.dart';

class AppBootstrap {
  const AppBootstrap({
    required this.config,
    required this.authService,
    required this.apiClient,
    required this.secureStorage,
    required this.authApiService,
  });

  factory AppBootstrap.initialize({
    required AppFlavor flavor,
    AppConfig? configOverride,
    SecureStorageService? secureStorageOverride,
    http.Client? httpClientOverride,
    AuthService? authServiceOverride,
    AuthApiService? authApiServiceOverride,
  }) {
    final config = configOverride ?? AppConfig.fromEnvironment(flavor: flavor);
    final secureStorage =
        secureStorageOverride ?? SecureStorageService(namespace: flavor.name);
    final authService =
        authServiceOverride ?? AuthService(secureStorage: secureStorage);
    final apiClient = ApiClient(
      config: config,
      authService: authService,
      client: httpClientOverride,
    );
    final authApiService =
        authApiServiceOverride ?? AuthApiService(apiClient: apiClient);
    authService.setAuthApiService(authApiService);

    return AppBootstrap(
      config: config,
      authService: authService,
      apiClient: apiClient,
      secureStorage: secureStorage,
      authApiService: authApiService,
    );
  }

  final AppConfig config;
  final AuthService authService;
  final ApiClient apiClient;
  final SecureStorageService secureStorage;
  final AuthApiService authApiService;

  Future<void> initializeAuthentication() => authService.restoreSession();
}
