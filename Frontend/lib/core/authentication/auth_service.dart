import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../network/api_exception.dart';
import '../storage/secure_storage_service.dart';
import 'auth_api_service.dart';
import 'auth_session.dart';

class AuthService extends ChangeNotifier {
  AuthService({
    SecureStorageService? secureStorage,
    AuthApiService? authApiService,
  }) : _secureStorage = secureStorage ?? SecureStorageService() {
    _authApiService = authApiService;
  }

  final SecureStorageService _secureStorage;
  AuthApiService? _authApiService;
  AuthSession _session = const AuthSession.unauthenticated();
  int _generation = 0;
  Future<bool>? _refreshing;
  bool _isRestoringSession = false;
  String? _restoreErrorMessage;

  AuthSession get session => _session;
  bool get isAuthenticated => _session.isAuthenticated;
  bool get hasAuthApi => _authApiService != null;
  String? get accessToken => _session.accessToken;
  String? get refreshToken => _session.refreshToken;
  int get sessionGeneration => _generation;
  bool get isRestoringSession => _isRestoringSession;
  String? get restoreErrorMessage => _restoreErrorMessage;

  void setAuthApiService(AuthApiService apiService) {
    _authApiService = apiService;
  }

  void updateSession(AuthSession nextSession) {
    _generation++;
    _session = nextSession;
    _isRestoringSession = false;
    _restoreErrorMessage = null;
    notifyListeners();
  }

  void completeOnboarding() {
    _session = _session.copyWith(needsOnboarding: false);
    notifyListeners();
  }

  AuthApiService get _api =>
      _authApiService ??
      (throw StateError('AuthApiService is not initialized.'));

  static const Duration _startupValidationTimeout = Duration(seconds: 6);
  static const String _unreachableRestoreMessage =
      'Unable to reach WiseInvestor server to verify your saved session. Check that the backend is running, then retry or sign in again.';

  Future<void> restoreSession() async {
    final generation = ++_generation;
    _isRestoringSession = true;
    _restoreErrorMessage = null;
    try {
      final access = await _secureStorage.getAccessToken();
      final refresh = await _secureStorage.getRefreshToken();
      if (generation != _generation) return;
      if (_empty(access) || _empty(refresh)) {
        await _clearForGeneration(generation);
        return;
      }

      // Credentials are available but must not be presented as a validated
      // session until the profile request succeeds.
      _session = AuthSession.restoring(
        accessToken: access!,
        refreshToken: refresh!,
      );
      notifyListeners();

      await _validateRestoredSession(generation);
    } catch (_) {
      await _clearForGeneration(generation);
    } finally {
      if (generation == _generation && _isRestoringSession) {
        _isRestoringSession = false;
        notifyListeners();
      }
    }
  }

  Future<void> _validateRestoredSession(int generation) async {
    try {
      final profile = await _api
          .fetchMe(allowAuthRetry: false)
          .timeout(_startupValidationTimeout);
      if (generation == _generation && profile.isNotEmpty) {
        _applyProfile(profile);
      } else if (generation == _generation) {
        _markRestoreTransientFailure();
      }
      return;
    } on ApiException catch (error) {
      if (generation != _generation) return;
      // Transient failures leave the stored credentials available for retry.
      if (!_isDefinitiveAuthFailure(error)) {
        _markRestoreTransientFailure();
        return;
      }
      if (!await refreshSessionToken()) {
        if (generation == _generation &&
            _session.status == AuthStatus.restoring) {
          _markRestoreTransientFailure();
        }
        return;
      }
    } catch (_) {
      // A network, timeout, or decoding failure does not prove stored
      // credentials invalid.
      if (generation == _generation) {
        _markRestoreTransientFailure();
      }
      return;
    }

    if (generation != _generation) return;
    try {
      final profile = await _api
          .fetchMe(allowAuthRetry: false)
          .timeout(_startupValidationTimeout);
      if (generation == _generation && profile.isNotEmpty) {
        _applyProfile(profile);
      } else if (generation == _generation) {
        _markRestoreTransientFailure();
      }
    } on ApiException catch (error) {
      if (generation == _generation && _isDefinitiveAuthFailure(error)) {
        await _clearForGeneration(generation);
      } else if (generation == _generation) {
        _markRestoreTransientFailure();
      }
    } catch (_) {
      // Keep rotated credentials after a transient profile/network failure.
      if (generation == _generation) {
        _markRestoreTransientFailure();
      }
    }
  }

  void _markRestoreTransientFailure() {
    _isRestoringSession = false;
    _restoreErrorMessage = _unreachableRestoreMessage;
    notifyListeners();
  }

  Future<String> login({
    required String email,
    required String password,
    String? organizationSlug,
  }) async {
    final response = await _api.login(
      email: email,
      password: password,
      organizationSlug: organizationSlug,
    );
    final challenge = response['challenge'];
    if (challenge is! String || challenge.isEmpty) {
      throw const FormatException('Missing sign-in challenge.');
    }
    return challenge;
  }

  Future<Map<String, dynamic>> register({
    required String firstName,
    String lastName = '',
    required String email,
    required String password,
    String? mobile,
    String? organizationSlug,
  }) => _api.register(
    firstName: firstName,
    lastName: lastName,
    email: email,
    password: password,
    mobile: mobile,
    organizationSlug: organizationSlug,
  );

  Future<void> verifyOtp({
    required String email,
    required String otp,
    String purpose = 'REGISTER_VERIFY',
    String? organizationSlug,
  }) async {
    final generation = ++_generation;
    final response = await _api.verifyOtp(
      email: email,
      otp: otp,
      purpose: purpose,
      organizationSlug: organizationSlug,
    );
    await _acceptAuthResponse(response, generation);
  }

  Future<void> requestLoginOtp({
    required String email,
    required String challenge,
    String? organizationSlug,
  }) => _api.requestLoginOtp(
    email: email,
    challenge: challenge,
    organizationSlug: organizationSlug,
  );

  Future<void> verifyLoginOtp({
    required String email,
    required String challenge,
    required String otp,
    String? organizationSlug,
  }) async {
    final generation = ++_generation;
    final response = await _api.verifyLoginOtp(
      email: email,
      challenge: challenge,
      otp: otp,
      organizationSlug: organizationSlug,
    );
    await _acceptAuthResponse(response, generation);
  }

  Future<Map<String, dynamic>> resendOtp({
    required String email,
    String purpose = 'REGISTER_VERIFY',
  }) => _api.resendOtp(email: email, purpose: purpose);

  Future<void> googleAuth({
    required String idToken,
    String? organizationSlug,
  }) async {
    final generation = ++_generation;
    final response = await _api.googleAuth(
      idToken: idToken,
      organizationSlug: organizationSlug,
    );
    await _acceptAuthResponse(response, generation);
  }

  Future<Map<String, dynamic>> requestPasswordReset({required String email}) =>
      _api.requestPasswordReset(email: email);

  Future<void> confirmPasswordReset({
    required String email,
    required String otp,
    required String newPassword,
  }) async {
    final generation = ++_generation;
    await _api.confirmPasswordReset(
      email: email,
      otp: otp,
      newPassword: newPassword,
    );
    if (generation == _generation) await clearSession();
  }

  Future<bool> refreshSessionToken() {
    final inFlight = _refreshing;
    if (inFlight != null) return inFlight;
    final future = _refreshToken();
    _refreshing = future;
    return future.whenComplete(() {
      if (identical(_refreshing, future)) _refreshing = null;
    });
  }

  Future<bool> _refreshToken() async {
    final generation = _generation;
    try {
      final refresh =
          _session.refreshToken ?? await _secureStorage.getRefreshToken();
      if (_empty(refresh)) {
        await _clearForGeneration(generation);
        return false;
      }
      final response = await _api.refreshToken(refreshToken: refresh!);
      final data = _tokenData(response);
      final access = _stringToken(data?['access']);
      final rotated = _stringToken(data?['refresh']);
      if (_empty(access) || _empty(rotated)) {
        // Never accept a partial or unexpected token pair, but a malformed
        // response is not proof that the stored refresh token was revoked.
        return false;
      }
      if (generation != _generation) return false;
      final effectiveRefresh = rotated!;
      await _secureStorage.saveTokens(
        accessToken: access!,
        refreshToken: effectiveRefresh,
      );
      if (generation != _generation) return false;
      _session = _session.copyWith(
        accessToken: access,
        refreshToken: effectiveRefresh,
      );
      notifyListeners();
      return true;
    } on ApiException catch (error) {
      if (_isDefinitiveAuthFailure(error)) {
        await _clearForGeneration(generation);
      }
      return false;
    } catch (_) {
      // Network, timeout, malformed payload or storage failure is not proof
      // that the stored refresh token is invalid.
      return false;
    }
  }

  Future<void> logout() async {
    final generation = ++_generation;
    final refresh = _session.refreshToken ?? await _safeStoredRefresh();
    // Start request while the current bearer access token is still available.
    final request = !_empty(refresh) && _authApiService != null
        ? _api.logout(refreshToken: refresh!)
        : Future<void>.value();
    _isRestoringSession = false;
    _restoreErrorMessage = null;
    _session = const AuthSession.unauthenticated();
    notifyListeners();
    try {
      await _secureStorage.clearTokens();
    } finally {
      if (generation == _generation) {
        try {
          await request;
        } catch (_) {
          // Local logout remains effective when the endpoint is unavailable.
        }
      }
    }
  }

  Future<void> clearSession() async {
    ++_generation;
    _isRestoringSession = false;
    _restoreErrorMessage = null;
    _session = const AuthSession.unauthenticated();
    notifyListeners();
    try {
      await _secureStorage.clearTokens();
    } catch (_) {
      // In-memory logout remains effective when platform storage is unavailable.
    }
  }

  Future<void> changePassword({
    String currentPassword = '',
    required String newPassword,
  }) async {
    final generation = ++_generation;
    await _api.changePassword(
      currentPassword: currentPassword,
      newPassword: newPassword,
    );
    if (generation == _generation) await clearSession();
  }

  Future<void> _acceptAuthResponse(
    Map<String, dynamic> response,
    int generation,
  ) async {
    if (generation != _generation) return;
    final responseData = _responseData(response);
    final data = responseData?['tokens'] is Map<String, dynamic>
        ? responseData!['tokens'] as Map<String, dynamic>
        : responseData;
    final access = _stringToken(data?['access']);
    final refresh = _stringToken(data?['refresh']);
    if (_empty(access) || _empty(refresh)) {
      throw const FormatException(
        'Authentication response did not contain a token pair.',
      );
    }
    await _secureStorage.saveTokens(
      accessToken: access!,
      refreshToken: refresh!,
    );
    if (generation != _generation) return;
    final userMap = responseData?['user'] is Map<String, dynamic>
        ? responseData!['user'] as Map<String, dynamic>
        : null;
    final roles = _roles(responseData?['user']);
    final isAdminOnly = roles.contains('ADMIN') && !roles.contains('USER');
    final needsOnboarding = isAdminOnly
        ? false
        : await shouldShowBrokerOnboarding(userMap);
    if (generation != _generation) return;
    _session = AuthSession(
      status: AuthStatus.authenticated,
      accessToken: access,
      refreshToken: refresh,
      role: roles.firstOrNull,
      roles: roles,
      user: userMap,
      needsOnboarding: needsOnboarding,
    );
    notifyListeners();
  }

  static Future<bool> shouldShowBrokerOnboarding(
    Map<String, dynamic>? userMap,
  ) async {
    final userKey =
        userMap?['email']?.toString() ??
        userMap?['username']?.toString() ??
        'default_user';
    try {
      final prefs = await SharedPreferences.getInstance();
      return !(prefs.getBool('broker_onboarding_skipped_$userKey') ?? false);
    } catch (_) {
      return true;
    }
  }

  static Map<String, dynamic>? _responseData(Map<String, dynamic> response) {
    return response['data'] is Map<String, dynamic>
        ? response['data'] as Map<String, dynamic>
        : response;
  }

  static Map<String, dynamic>? _tokenData(Map<String, dynamic> response) {
    final data = response['data'] is Map<String, dynamic>
        ? response['data'] as Map<String, dynamic>
        : response;
    return data['tokens'] is Map<String, dynamic>
        ? data['tokens'] as Map<String, dynamic>
        : data;
  }

  static String? _stringToken(dynamic value) =>
      value is String && value.isNotEmpty ? value : null;

  static bool _empty(String? value) => value == null || value.isEmpty;

  static List<String> _roles(dynamic user) {
    final roles = user is Map<String, dynamic> ? user['roles'] : null;
    return roles is List
        ? roles.map((role) => role.toString()).toList()
        : <String>[];
  }

  void _applyProfile(Map<String, dynamic> profile) {
    final roles = _roles(profile);
    _isRestoringSession = false;
    _restoreErrorMessage = null;
    _session = _session.copyWith(
      status: AuthStatus.authenticated,
      role: roles.firstOrNull,
      roles: roles,
      user: profile,
    );
    notifyListeners();
  }

  /// Backend auth failures are definitive only for rejected credentials.
  /// Infrastructure failures (network, timeout, 5xx, 429) and malformed
  /// responses must leave stored tokens available for a later retry.
  static const Set<String> _definitiveAuthCodes = <String>{
    'AUTHENTICATION_FAILED',
    'PERMISSION_DENIED',
    'TOKEN_NOT_VALID',
    'INVALID_TOKEN',
    'INVALID_REFRESH_TOKEN',
    'TOKEN_INVALID',
    'TOKEN_EXPIRED',
    'TOKEN_REVOKED',
    'TOKEN_BLACKLISTED',
    'REFRESH_TOKEN_INVALID',
    'REFRESH_TOKEN_EXPIRED',
    'REFRESH_TOKEN_REVOKED',
    'REFRESH_TOKEN_BLACKLISTED',
  };

  static bool _isDefinitiveAuthFailure(ApiException error) {
    final status = error.statusCode;
    if (status == 401 || status == 403) return true;
    return _hasDefinitiveAuthCode(error.code) ||
        _containsDefinitiveAuthCode(error.details);
  }

  static bool _hasDefinitiveAuthCode(String? code) =>
      code != null && _definitiveAuthCodes.contains(code.toUpperCase());

  static bool _containsDefinitiveAuthCode(dynamic value) {
    if (value == null) return false;
    if (value is String) return _hasDefinitiveAuthCode(value);
    if (value is Map) {
      return value.entries.any(
        (entry) =>
            _hasDefinitiveAuthCode(entry.key?.toString()) ||
            _containsDefinitiveAuthCode(entry.value),
      );
    }
    if (value is Iterable) {
      return value.any(_containsDefinitiveAuthCode);
    }
    return false;
  }

  Future<void> _clearForGeneration(int generation) async {
    try {
      await _secureStorage.clearTokens();
    } finally {
      if (generation == _generation) {
        _isRestoringSession = false;
        _restoreErrorMessage = null;
        _session = const AuthSession.unauthenticated();
        notifyListeners();
      }
    }
  }

  Future<String?> _safeStoredRefresh() async {
    try {
      return await _secureStorage.getRefreshToken();
    } catch (_) {
      return null;
    }
  }
}

extension<T> on List<T> {
  T? get firstOrNull => isEmpty ? null : first;
}
