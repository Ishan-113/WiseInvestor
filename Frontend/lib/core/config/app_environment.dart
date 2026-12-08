import 'package:flutter/foundation.dart'
    show TargetPlatform, defaultTargetPlatform, kIsWeb;

enum AppEnvironment {
  development,
  staging,
  production,
}

enum AppFlavor {
  user,
  admin,
}

class AppConfig {
  const AppConfig({
    required this.environment,
    required this.flavor,
    required this.apiBaseUrl,
    this.requestTimeout = const Duration(seconds: 30),
    this.enableLogging = true,
  });

  factory AppConfig.fromEnvironment({required AppFlavor flavor}) {
    const rawEnv = String.fromEnvironment(
      'APP_ENV',
      defaultValue: 'development',
    );
    const customBaseUrl = String.fromEnvironment('API_BASE_URL');

    final environment = switch (rawEnv.toLowerCase()) {
      'staging' => AppEnvironment.staging,
      'production' => AppEnvironment.production,
      _ => AppEnvironment.development,
    };

    final defaultBaseUrl = switch (environment) {
      AppEnvironment.development => _developmentApiBaseUrl,
      AppEnvironment.staging => 'https://staging-api.wiseinvestor.local/api/v1',
      AppEnvironment.production => 'https://api.wiseinvestor.local/api/v1',
    };

    return AppConfig(
      environment: environment,
      flavor: flavor,
      apiBaseUrl: customBaseUrl.isNotEmpty ? customBaseUrl : defaultBaseUrl,
      enableLogging: environment != AppEnvironment.production,
    );
  }

  final AppEnvironment environment;
  final AppFlavor flavor;
  final String apiBaseUrl;
  final Duration requestTimeout;
  final bool enableLogging;

  String get appTitle => switch (flavor) {
        AppFlavor.user => 'WiseInvestor',
        AppFlavor.admin => 'WiseInvestor Admin',
      };
}

String get _developmentApiBaseUrl {
  if (!kIsWeb && defaultTargetPlatform == TargetPlatform.android) {
    // Android emulators reach the host machine through this special gateway.
    // Physical devices should pass API_BASE_URL with the host LAN URL.
    return 'http://10.0.2.2:8000/api/v1';
  }
  return 'http://127.0.0.1:8000/api/v1';
}
