import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;

import '../authentication/auth_service.dart';
import '../authentication/auth_session.dart';
import '../config/app_environment.dart';
import '../../shared/utilities/app_logger.dart';
import 'api_exception.dart';

enum HttpMethod { get, post, put, patch, delete }

class ApiClient {
  ApiClient({
    required this.config,
    required this.authService,
    http.Client? client,
  }) : _client = client ?? http.Client();

  final AppConfig config;
  final AuthService authService;
  final http.Client _client;

  /// A profile name/phone edit increments sessionGeneration but does not
  /// change the authenticated read scope. Any other identity, credential,
  /// membership or role change fails closed and clears repository data.
  bool sameAuthenticatedReadScope(AuthSession previous) {
    final current = authService.session;
    if (!previous.isAuthenticated ||
        !current.isAuthenticated ||
        previous.accessToken != current.accessToken ||
        previous.refreshToken != current.refreshToken ||
        previous.role != current.role ||
        jsonEncode(previous.roles) != jsonEncode(current.roles))
      return false;
    const profileOnly = {'first_name', 'last_name', 'mobile', 'updated_at'};
    Map<String, dynamic> scope(AuthSession session) => {
      for (final key in (session.user?.keys.toList() ?? <String>[])..sort())
        if (!profileOnly.contains(key)) key: session.user![key],
    };
    return jsonEncode(scope(previous)) == jsonEncode(scope(current));
  }

  // Only concurrent identical dashboard list reads are shared. The HTTP
  // response is decoded separately for every caller (no mutable model cache).
  final Map<String, Future<http.Response>> _inFlightLists = {};
  static const _sharedListEndpoints = {'orders/', 'brokers/accounts/'};

  Future<http.Response> _getResponse(
    String endpoint,
    Uri uri,
    Map<String, String> headers,
    int generation,
    Duration timeout,
    bool reuseInFlight,
  ) async {
    final path = endpoint.startsWith('/') ? endpoint.substring(1) : endpoint;
    if (!_sharedListEndpoints.contains(path) ||
        uri.hasQuery ||
        !headers.containsKey('Authorization')) {
      return _client.get(uri, headers: headers).timeout(timeout);
    }
    final names = headers.keys.toList()..sort();
    // Full request identity (including access token and tenant headers) is
    // never logged and only exists while this request is in flight.
    final key = jsonEncode([
      uri.toString(),
      generation,
      timeout.inMicroseconds,
      for (final name in names) [name, headers[name]],
    ]);
    final pending = _inFlightLists[key];
    if (reuseInFlight && pending != null) return pending;
    final response = _client.get(uri, headers: headers).timeout(timeout);
    _inFlightLists[key] = response;
    try {
      return await response;
    } finally {
      if (identical(_inFlightLists[key], response)) _inFlightLists.remove(key);
    }
  }

  static const Set<String> _sensitiveQueryParameterNames = <String>{
    'requesttoken',
    'state',
    'accesstoken',
    'refreshtoken',
    'apikey',
    'apisecret',
    'token',
    'code',
    'authorization',
    'checksum',
  };

  static bool _isSensitiveName(String name) {
    final normalized = name.toLowerCase().replaceAll(RegExp(r'[^a-z0-9]'), '');
    return _sensitiveQueryParameterNames.contains(normalized) ||
        normalized.contains('token') ||
        normalized.contains('secret') ||
        normalized.contains('authorization') ||
        normalized.contains('apikey') ||
        normalized.contains('credential');
  }

  static Uri _sanitizeUri(Uri uri) {
    final safeParameters = <String, List<String>>{};
    uri.queryParametersAll.forEach((name, values) {
      safeParameters[name] = _isSensitiveName(name)
          ? List<String>.filled(values.length, 'REDACTED')
          : values;
    });
    return uri.replace(queryParameters: safeParameters, fragment: '');
  }

  static Map<String, String> _sanitizeHeaders(Map<String, String> headers) => {
    for (final entry in headers.entries)
      entry.key: _isSensitiveName(entry.key) ? 'REDACTED' : entry.value,
  };

  Uri buildUri(String endpoint, {Map<String, String>? queryParameters}) {
    final normalizedBase = config.apiBaseUrl.endsWith('/')
        ? config.apiBaseUrl.substring(0, config.apiBaseUrl.length - 1)
        : config.apiBaseUrl;
    final normalizedEndpoint = endpoint.startsWith('/')
        ? endpoint
        : '/$endpoint';

    final uri = Uri.parse('$normalizedBase$normalizedEndpoint');
    if (queryParameters == null || queryParameters.isEmpty) {
      return uri;
    }

    return uri.replace(
      queryParameters: {...uri.queryParameters, ...queryParameters},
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

    final token = authService.accessToken;
    if (includeAuth && token != null && token.isNotEmpty) {
      headers['Authorization'] = 'Bearer $token';
    }

    if (extraHeaders != null && extraHeaders.isNotEmpty) {
      headers.addAll(extraHeaders);
    }

    return Map.unmodifiable(headers);
  }

  static const Set<String> _nonRetryableAuthEndpoints = <String>{
    'auth/login',
    'auth/register',
    'auth/verify-otp',
    'auth/resend-otp',
    'auth/login-otp/request',
    'auth/login-otp/verify',
    'auth/google',
    'auth/token/refresh',
    'auth/logout',
    'auth/password-reset/request',
    'auth/password-reset/confirm',
  };

  static const Set<String> _nonSessionAuthErrorCodes = <String>{
    'INVALID_CURRENT_PASSWORD',
    'INVALID_CREDENTIALS',
    'INVALID_OTP',
    'INVALID_GOOGLE_TOKEN',
    'INVALID_GOOGLE_AUDIENCE',
    'INVALID_GOOGLE_ISSUER',
    'GOOGLE_EMAIL_UNVERIFIED',
    'INVALID_GOOGLE_CLAIMS',
  };

  Future<dynamic> get(
    String endpoint, {
    Map<String, String>? queryParameters,
    Map<String, String>? headers,
    bool includeAuth = true,
    bool allowAuthRetry = true,
    bool reuseInFlight = true,
  }) async {
    return _sendRequest(
      HttpMethod.get,
      endpoint,
      queryParameters: queryParameters,
      headers: headers,
      includeAuth: includeAuth,
      allowAuthRetry: allowAuthRetry,
      reuseInFlight: reuseInFlight,
    );
  }

  Future<dynamic> uploadPaymentProof(
    String reference,
    String slug,
    String utr,
    List<int> screenshot,
  ) async {
    final request =
        http.MultipartRequest(
            'POST',
            buildUri('/payments/manual-qr/proof/$reference/'),
          )
          ..followRedirects = false
          ..headers.addAll({...buildHeaders()}..remove('Content-Type'))
          ..fields.addAll({'organization_slug': slug, 'utr': utr})
          ..files.add(
            http.MultipartFile.fromBytes(
              'screenshot',
              screenshot,
              filename: 'proof',
            ),
          );
    final stream = await _client.send(request).timeout(config.requestTimeout);
    return _handleResponse(
      await http.Response.fromStream(stream).timeout(config.requestTimeout),
    );
  }

  Future<dynamic> post(
    String endpoint, {
    Object? body,
    Map<String, String>? queryParameters,
    Map<String, String>? headers,
    bool includeAuth = true,
    bool allowAuthRetry = true,
    bool Function()? retryStillValid,
    Duration? requestTimeout,
  }) async {
    return _sendRequest(
      HttpMethod.post,
      endpoint,
      body: body,
      queryParameters: queryParameters,
      headers: headers,
      includeAuth: includeAuth,
      allowAuthRetry: allowAuthRetry,
      retryStillValid: retryStillValid,
      requestTimeout: requestTimeout,
    );
  }

  Future<dynamic> put(
    String endpoint, {
    Object? body,
    Map<String, String>? queryParameters,
    Map<String, String>? headers,
    bool includeAuth = true,
    bool allowAuthRetry = true,
  }) async {
    return _sendRequest(
      HttpMethod.put,
      endpoint,
      body: body,
      queryParameters: queryParameters,
      headers: headers,
      includeAuth: includeAuth,
      allowAuthRetry: allowAuthRetry,
    );
  }

  Future<dynamic> patch(
    String endpoint, {
    Object? body,
    Map<String, String>? queryParameters,
    Map<String, String>? headers,
    bool includeAuth = true,
    bool allowAuthRetry = true,
  }) async {
    return _sendRequest(
      HttpMethod.patch,
      endpoint,
      body: body,
      queryParameters: queryParameters,
      headers: headers,
      includeAuth: includeAuth,
      allowAuthRetry: allowAuthRetry,
    );
  }

  Future<dynamic> delete(
    String endpoint, {
    Object? body,
    Map<String, String>? queryParameters,
    Map<String, String>? headers,
    bool includeAuth = true,
    bool allowAuthRetry = true,
  }) async {
    return _sendRequest(
      HttpMethod.delete,
      endpoint,
      body: body,
      queryParameters: queryParameters,
      headers: headers,
      includeAuth: includeAuth,
      allowAuthRetry: allowAuthRetry,
    );
  }

  Future<dynamic> _sendRequest(
    HttpMethod method,
    String endpoint, {
    Object? body,
    Map<String, String>? queryParameters,
    Map<String, String>? headers,
    bool includeAuth = true,
    bool allowAuthRetry = true,
    bool isRetryAfterRefresh = false,
    bool Function()? retryStillValid,
    bool reuseInFlight = true,
    Duration? requestTimeout,
  }) async {
    final uri = buildUri(endpoint, queryParameters: queryParameters);
    final hasExplicitAuth = _hasExplicitAuthorizationHeader(headers);
    final sentAccessToken = includeAuth && !hasExplicitAuth
        ? authService.accessToken
        : null;
    final requestGeneration = authService.sessionGeneration;
    final requestHeaders = buildHeaders(
      extraHeaders: headers,
      includeAuth: includeAuth,
    );

    if (config.enableLogging) {
      AppLogger.info(
        'API Request: ${method.name.toUpperCase()} ${_sanitizeUri(uri)} '
        '(headers: ${_sanitizeHeaders(requestHeaders)})',
      );
    }

    // A write (including the legacy state-changing broker callback GET)
    // invalidates sharing before and after it completes. Never cache results.
    final isMutation =
        method != HttpMethod.get || uri.path.endsWith('/brokers/callback/');
    if (isMutation) _inFlightLists.clear();
    try {
      http.Response response;
      final encodedBody = body != null ? jsonEncode(body) : null;

      switch (method) {
        case HttpMethod.get:
          response = await _getResponse(
            endpoint,
            uri,
            requestHeaders,
            requestGeneration,
            requestTimeout ?? config.requestTimeout,
            reuseInFlight,
          );
          break;
        case HttpMethod.post:
          response = await _client
              .post(uri, headers: requestHeaders, body: encodedBody)
              .timeout(requestTimeout ?? config.requestTimeout);
          break;
        case HttpMethod.put:
          response = await _client
              .put(uri, headers: requestHeaders, body: encodedBody)
              .timeout(requestTimeout ?? config.requestTimeout);
          break;
        case HttpMethod.patch:
          response = await _client
              .patch(uri, headers: requestHeaders, body: encodedBody)
              .timeout(requestTimeout ?? config.requestTimeout);
          break;
        case HttpMethod.delete:
          response = await _client
              .delete(uri, headers: requestHeaders, body: encodedBody)
              .timeout(requestTimeout ?? config.requestTimeout);
          break;
      }

      return _handleResponse(response);
    } on SocketException catch (exc) {
      throw ApiException(
        message:
            'Network connection error. Please check your internet connection.',
        code: 'NETWORK_ERROR',
        details: exc.toString(),
      );
    } on TimeoutException catch (exc) {
      throw ApiException(
        message: 'The request timed out. Please try again.',
        code: 'TIMEOUT_ERROR',
        details: exc.toString(),
      );
    } on FormatException catch (exc) {
      throw ApiException(
        message: 'Malformed response received from server.',
        code: 'MALFORMED_RESPONSE',
        details: exc.toString(),
      );
    } on ApiException catch (error) {
      if (_canAttemptAuthRefresh(
        endpoint: endpoint,
        includeAuth: includeAuth,
        allowAuthRetry: allowAuthRetry,
        hasExplicitAuth: hasExplicitAuth,
        sentAccessToken: sentAccessToken,
        error: error,
      )) {
        if (authService.sessionGeneration != requestGeneration ||
            retryStillValid?.call() == false) {
          rethrow;
        }

        final currentToken = authService.accessToken;
        bool refreshed;
        if (currentToken != null &&
            currentToken.isNotEmpty &&
            currentToken != sentAccessToken) {
          // Another concurrent request already rotated the token pair.
          refreshed = true;
        } else if (currentToken == null || currentToken.isEmpty) {
          refreshed = false;
        } else {
          refreshed = await authService.refreshSessionToken();
        }

        if (refreshed &&
            retryStillValid?.call() != false &&
            authService.sessionGeneration == requestGeneration &&
            authService.accessToken != null &&
            authService.accessToken!.isNotEmpty) {
          return _sendRequest(
            method,
            endpoint,
            body: body,
            queryParameters: queryParameters,
            headers: headers,
            includeAuth: includeAuth,
            allowAuthRetry: false,
            isRetryAfterRefresh: true,
            reuseInFlight: reuseInFlight,
            requestTimeout: requestTimeout,
          );
        }
      } else if (isRetryAfterRefresh &&
          includeAuth &&
          !hasExplicitAuth &&
          authService.sessionGeneration == requestGeneration &&
          _isAccessTokenAuthFailure(error)) {
        await authService.clearSession();
      }
      rethrow;
    } catch (exc) {
      throw ApiException(
        message: 'Request failed: $exc',
        code: 'REQUEST_FAILED',
        details: exc.toString(),
      );
    } finally {
      if (isMutation) _inFlightLists.clear();
    }
  }

  static bool _hasExplicitAuthorizationHeader(Map<String, String>? headers) {
    if (headers == null || headers.isEmpty) return false;
    return headers.keys.any((key) => key.toLowerCase() == 'authorization');
  }

  static bool _isNonRetryableAuthEndpoint(String endpoint) {
    final pathOnly = endpoint.split('?').first;
    final trimmed = pathOnly.replaceAll(RegExp(r'^/+|/+$'), '').toLowerCase();
    return _nonRetryableAuthEndpoints.any(
      (candidate) => trimmed == candidate || trimmed.endsWith('/$candidate'),
    );
  }

  static bool _isAccessTokenAuthFailure(ApiException error) {
    if (error.statusCode != 401) return false;
    return !_nonSessionAuthErrorCodes.contains(error.code.toUpperCase());
  }

  static bool _canAttemptAuthRefresh({
    required String endpoint,
    required bool includeAuth,
    required bool allowAuthRetry,
    required bool hasExplicitAuth,
    required String? sentAccessToken,
    required ApiException error,
  }) {
    if (!allowAuthRetry || !includeAuth || hasExplicitAuth) return false;
    if (sentAccessToken == null || sentAccessToken.isEmpty) return false;
    if (_isNonRetryableAuthEndpoint(endpoint)) return false;
    return _isAccessTokenAuthFailure(error);
  }

  dynamic _handleResponse(http.Response response) {
    dynamic decodedBody;
    try {
      decodedBody = response.body.isNotEmpty ? jsonDecode(response.body) : null;
    } catch (_) {
      decodedBody = response.body;
    }

    if (response.statusCode >= 200 && response.statusCode < 300) {
      if (decodedBody is Map<String, dynamic> &&
          decodedBody.containsKey('success')) {
        final success = decodedBody['success'];
        if (success == true) {
          if (decodedBody.containsKey('data')) {
            return decodedBody['data'];
          }
          return decodedBody;
        } else if (decodedBody.containsKey('error')) {
          final error = decodedBody['error'];
          if (error is Map<String, dynamic>) {
            throw ApiException(
              message: error['message']?.toString() ?? 'Request failed.',
              code: error['code']?.toString() ?? 'API_ERROR',
              statusCode: response.statusCode,
              details: error['details'],
              requestId: error['request_id']?.toString(),
            );
          }
        }
      }
      return decodedBody;
    } else {
      String message = 'Request failed with status ${response.statusCode}';
      String code = 'HTTP_${response.statusCode}';
      dynamic details;
      String? requestId;

      if (decodedBody is Map<String, dynamic>) {
        if (decodedBody.containsKey('error')) {
          final error = decodedBody['error'];
          if (error is Map<String, dynamic>) {
            message = error['message']?.toString() ?? message;
            code = error['code']?.toString() ?? code;
            details = error['details'];
            requestId = error['request_id']?.toString();
          }
        } else if (decodedBody.containsKey('detail')) {
          message = decodedBody['detail'].toString();
        } else if (decodedBody.containsKey('message')) {
          message = decodedBody['message'].toString();
        }
      }

      throw ApiException(
        message: message,
        code: code,
        statusCode: response.statusCode,
        details: details,
        requestId: requestId,
      );
    }
  }
}
