import 'package:http/http.dart' as http;
import 'package:flutter/foundation.dart' show kIsWeb;

import '../authentication/auth_api_service.dart';
import '../authentication/auth_service.dart';
import '../config/app_environment.dart';
import '../network/api_client.dart';
import '../organizations/organization_api_service.dart';
import '../organizations/organization_context_controller.dart';
import '../storage/secure_storage_service.dart';

class AppBootstrap {
  const AppBootstrap({
    required this.config,
    required this.authService,
    required this.apiClient,
    required this.secureStorage,
    required this.authApiService,
    this.organizationApiService,
    this.organizationContext,
  });

  factory AppBootstrap.initialize({
    required AppFlavor flavor,
    AppConfig? configOverride,
    SecureStorageService? secureStorageOverride,
    http.Client? httpClientOverride,
    AuthService? authServiceOverride,
    AuthApiService? authApiServiceOverride,
    OrganizationApiService? organizationApiServiceOverride,
    OrganizationContextController? organizationContextOverride,
    Uri? startupUri,
  }) {
    final config = configOverride ?? AppConfig.fromEnvironment(flavor: flavor);
    final tenantScope = flavor == AppFlavor.user
        ? tenantScopeFromUri(startupUri ?? (kIsWeb ? Uri.base : null))
        : null;
    final namespace = tenantScope == null
        ? flavor.name
        : '${flavor.name}_tenant_$tenantScope';
    final secureStorage =
        secureStorageOverride ?? SecureStorageService(namespace: namespace);
    final authService =
        authServiceOverride ??
        AuthService(secureStorage: secureStorage, tenantScope: tenantScope);
    final apiClient = ApiClient(
      config: config,
      authService: authService,
      client: httpClientOverride,
    );
    final authApiService =
        authApiServiceOverride ?? AuthApiService(apiClient: apiClient);
    authService.setAuthApiService(authApiService);
    final organizationApiService =
        organizationApiServiceOverride ??
        OrganizationApiService(apiClient: apiClient);
    final organizationContext =
        organizationContextOverride ??
        OrganizationContextController(
          apiService: organizationApiService,
          scopeSlug: tenantScope,
        );

    return AppBootstrap(
      config: config,
      authService: authService,
      apiClient: apiClient,
      secureStorage: secureStorage,
      authApiService: authApiService,
      organizationApiService: organizationApiService,
      organizationContext: organizationContext,
    );
  }

  /// Explicit portal URLs own independent sessions on the same browser origin.
  /// Never reuse the old unscoped user storage for a tenant portal.
  static String? tenantScopeFromUri(Uri? uri) {
    if (uri == null) return null;
    final path = uri.fragment.startsWith('/') ? uri.fragment : uri.path;
    return RegExp(r'^/p/([a-zA-Z0-9_-]+)(?:/|$)').firstMatch(path)?.group(1);
  }

  final AppConfig config;
  final AuthService authService;
  final ApiClient apiClient;
  final SecureStorageService secureStorage;
  final AuthApiService authApiService;
  final OrganizationApiService? organizationApiService;
  final OrganizationContextController? organizationContext;

  Future<void> initializeAuthentication() => authService.restoreSession();
}
