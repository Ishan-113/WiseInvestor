import '../authentication/auth_service.dart';
import '../config/app_environment.dart';

enum HttpMethod {
  get,
  post,
  put,
  patch,
  delete,
}

class ApiClient {
  const ApiClient({
    required this.config,
    required this._authService,
  });

  final AppConfig config;
  final AuthService _authService;

  Uri buildUri(
    String endpoint, {
    Map<String, String>? queryParameters,
  }) {
    final normalizedBase = config.apiBaseUrl.endsWith('/')
        ? config.apiBaseUrl.substring(0, config.apiBaseUrl.length - 1)
        : config.apiBaseUrl;
    final normalizedEndpoint =
        endpoint.startsWith('/') ? endpoint : '/$endpoint';

    final uri = Uri.parse('$normalizedBase$normalizedEndpoint');
    if (queryParameters == null || queryParameters.isEmpty) {
      return uri;
    }

    return uri.replace(
      queryParameters: {
        ...uri.queryParameters,
        ...queryParameters,
      },
    );
  }

  Map<String, String> buildHeaders({
    Map<String, String>? extraHeaders,
    bool includeAuth = true,
  }) {
    final headers = <String, String>{
      'Accept': 'application/json',
      'Content-Type': 'application/json',
    };

    final token = _authService.accessToken;
    if (includeAuth && token != null && token.isNotEmpty) {
      headers['Authorization'] = 'Bearer $token';
    }

    if (extraHeaders != null && extraHeaders.isNotEmpty) {
      headers.addAll(extraHeaders);
    }

    return Map.unmodifiable(headers);
  }
}
