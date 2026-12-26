import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../network/api_exception.dart';
import '../storage/secure_storage_service.dart';
import '../storage/session_lock.dart'
    if (dart.library.js_interop) '../storage/session_lock_web.dart';
import 'auth_api_service.dart';
import 'auth_session.dart';

class AuthService extends ChangeNotifier {
  AuthService({
    SecureStorageService? secureStorage,
    AuthApiService? authApiService,
    this.tenantScope,
  }) : _secureStorage = secureStorage ?? SecureStorageService() {
    _authApiService = authApiService;
  }

  final SecureStorageService _secureStorage;
  final String? tenantScope;
  (String?, String?) _ownedPair = (null, null);
  String? _loginId;
  Timer? _expiryTimer;
  AuthApiService? _authApiService;
  AuthSession _session = const AuthSession.unauthenticated();
  int _generation = 0;
  Future<bool>? _refreshing;
  int? _refreshingGeneration;
  String? _deliveryChallenge;
  String? _deliveryStatus;
  int _deliveryExpirySeconds = 300;
  bool _isRestoringSession = false;
  String? _restoreErrorMessage;

  AuthSession get session => _session;
  bool get isAuthenticated =>
      _session.isAuthenticated &&
      !_expired(_session.refreshToken ?? _session.accessToken);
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
    if (_ownedPair.$2 != nextSession.refreshToken)
      _loginId = _tokenId(nextSession.refreshToken);
    _ownedPair = (nextSession.accessToken, nextSession.refreshToken);
    _scheduleExpiry();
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
  static const String _storageRestoreMessage =
      'Unable to read your saved session securely. Retry before choosing Sign In Again.';

  // The server signs and enforces this claim. Reading it locally is only for
  // UI expiry and preventing a pointless refresh after the deadline.
  static Object? _claim(String? token, String key) {
    if (token == null) return null;
    try {
      final pieces = token.split('.');
      if (pieces.length != 3) return null;
      final decoded = jsonDecode(
        utf8.decode(base64Url.decode(base64Url.normalize(pieces[1]))),
      );
      return decoded is Map ? decoded[key] : null;
    } catch (_) {
      return null;
    }
  }

  static DateTime? sessionDeadline(String? token) {
    final stamp = _claim(token, 'session_expires_at');
    return stamp is int && stamp.abs() <= 8640000000000
        ? DateTime.fromMillisecondsSinceEpoch(stamp * 1000, isUtc: true)
        : null;
  }

  // Track the original refresh JTI across rotations for local logout only.
  static String? _tokenId(String? token) => _stringToken(_claim(token, 'jti'));

  static bool _expired(String? token) {
    final deadline = sessionDeadline(token);
    return deadline != null && !deadline.isAfter(DateTime.now());
  }

  void _scheduleExpiry() {
    _expiryTimer?.cancel();
    final deadline = sessionDeadline(
      _session.refreshToken ?? _session.accessToken,
    );
    if (deadline == null) return;
    final remaining = deadline.difference(DateTime.now());
    _expiryTimer = Timer(
      remaining.isNegative ? Duration.zero : remaining,
      clearSession,
    );
  }

  Future<(String?, String?)> _readPair() async => (
    await _secureStorage.getAccessToken(),
    await _secureStorage.getRefreshToken(),
  );

  Future<void> _savePair(
    String access,
    String refresh, {
    String? loginId,
  }) async {
    await _secureStorage.saveTokens(
      accessToken: access,
      refreshToken: refresh,
      loginId: loginId,
    );
    _loginId = loginId ?? _tokenId(refresh);
    _ownedPair = (access, refresh);
  }

  Future<void> _acceptRestoredProfile(
    int generation,
    Map<String, dynamic> profile,
  ) async {
    await withSessionLock(() async {
      final stored = await _readPair();
      if (generation != _generation) return;
      if (stored != _ownedPair) {
        _forgetSession();
        return;
      }
      _applyProfile(profile);
    });
  }

  String? _scopeFor(String? requested) {
    if (tenantScope != null && requested != null && requested != tenantScope) {
      throw StateError(
        'Open the other organization portal in a separate browser tab.',
      );
    }
    return tenantScope ?? requested;
  }

  bool _profileBelongsToScope(Map<String, dynamic>? profile) {
    if (tenantScope == null) return true;
    final memberships = profile?['organizations'];
    return memberships is List &&
        memberships.whereType<Map>().any(
          (entry) =>
              entry['organization_slug'] == tenantScope &&
              entry['is_active'] != false,
        );
  }

  @override
  void dispose() {
    ++_generation;
    _expiryTimer?.cancel();
    super.dispose();
  }

  Future<void> restoreSession() async {
    final generation = ++_generation;
    _isRestoringSession = true;
    _restoreErrorMessage = null;
    _expiryTimer?.cancel();
    // Do not present old account data or flash a login form during storage IO.
    _session = const AuthSession(status: AuthStatus.restoring);
    notifyListeners();
    try {
      String? access, refresh;
      try {
        await withSessionLock(() async {
          final pair = await _readPair();
          final loginId = await _secureStorage.getLoginId();
          if (generation != _generation) return;
          _loginId = loginId ?? _tokenId(pair.$2);
          _ownedPair = pair;
          (access, refresh) = pair;
        });
      } catch (_) {
        // A transient storage read error proves nothing about token validity.
        // Keep the saved credentials for an explicit, server-validated retry.
        if (generation == _generation) {
          _markRestoreTransientFailure(_storageRestoreMessage);
        }
        return;
      }
      if (generation != _generation) return;
      if (_empty(access) || _empty(refresh) || _expired(refresh)) {
        await _clearForGeneration(generation);
        return;
      }

      // Credentials are available but must not be presented as a validated
      // session until the profile request succeeds.
      _session = AuthSession.restoring(
        accessToken: access!,
        refreshToken: refresh!,
      );
      _scheduleExpiry();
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
        if (_profileBelongsToScope(profile)) {
          await _acceptRestoredProfile(generation, profile);
        } else {
          await _clearForGeneration(generation);
        }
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
        if (_profileBelongsToScope(profile)) {
          await _acceptRestoredProfile(generation, profile);
        } else {
          await _clearForGeneration(generation);
        }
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

  void _markRestoreTransientFailure([
    String message = _unreachableRestoreMessage,
  ]) {
    _isRestoringSession = false;
    _restoreErrorMessage = message;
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
      organizationSlug: _scopeFor(organizationSlug),
    );
    final challenge = response['challenge'];
    if (challenge is! String || challenge.isEmpty) {
      throw const FormatException('Missing sign-in challenge.');
    }
    _deliveryChallenge = challenge;
    _deliveryStatus = response['delivery_status']?.toString();
    final expiry = response['otp_expires_in_seconds'];
    _deliveryExpirySeconds = expiry is int && expiry > 0 ? expiry : 300;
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
    organizationSlug: _scopeFor(organizationSlug),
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
      organizationSlug: _scopeFor(organizationSlug),
    );
    await _acceptAuthResponse(response, generation);
  }

  int loginDeliveryExpirySeconds(String challenge) =>
      _deliveryChallenge == challenge ? _deliveryExpirySeconds : 300;

  String? loginDeliveryState(String challenge) =>
      _deliveryChallenge == challenge ? _deliveryStatus : null;

  Future<void> requestLoginOtp({
    required String email,
    required String challenge,
    String? organizationSlug,
  }) async {
    final response = await _api.requestLoginOtp(
      email: email,
      challenge: challenge,
      organizationSlug: _scopeFor(organizationSlug),
    );
    _deliveryChallenge = challenge;
    _deliveryStatus = response['delivery_status']?.toString();
    final expiry = response['otp_expires_in_seconds'];
    _deliveryExpirySeconds = expiry is int && expiry > 0 ? expiry : 300;
  }

  Future<String> pollLoginDelivery({
    required String email,
    required String challenge,
    String? organizationSlug,
  }) => _api.loginOtpDeliveryStatus(
    email: email,
    challenge: challenge,
    organizationSlug: _scopeFor(organizationSlug),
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
      organizationSlug: _scopeFor(organizationSlug),
    );
    await _acceptAuthResponse(response, generation);
  }

  Future<Map<String, dynamic>> resendOtp({
    required String email,
    String purpose = 'REGISTER_VERIFY',
    String? organizationSlug,
  }) => _api.resendOtp(
    email: email,
    purpose: purpose,
    organizationSlug: _scopeFor(organizationSlug),
  );

  Future<void> googleAuth({
    required String idToken,
    String? organizationSlug,
  }) async {
    final generation = ++_generation;
    final response = await _api.googleAuth(
      idToken: idToken,
      organizationSlug: _scopeFor(organizationSlug),
    );
    await _acceptAuthResponse(response, generation);
  }

  Future<Map<String, dynamic>> requestPasswordReset({
    required String email,
    String? organizationSlug,
  }) => _api.requestPasswordReset(
    email: email,
    organizationSlug: _scopeFor(organizationSlug),
  );

  Future<void> confirmPasswordReset({
    required String email,
    String? organizationSlug,
    required String otp,
    required String newPassword,
  }) async {
    final generation = ++_generation;
    await _api.confirmPasswordReset(
      email: email,
      organizationSlug: _scopeFor(organizationSlug),
      otp: otp,
      newPassword: newPassword,
    );
    if (generation == _generation) await clearSession();
  }

  Future<bool> refreshSessionToken() {
    final inFlight = _refreshing;
    if (inFlight != null && _refreshingGeneration == _generation)
      return inFlight;
    final future = _refreshToken();
    _refreshing = future;
    _refreshingGeneration = _generation;
    return future.whenComplete(() {
      if (identical(_refreshing, future)) _refreshing = null;
    });
  }

  Future<bool> _refreshToken() async {
    final generation = _generation;
    try {
      final refresh = _session.refreshToken;
      if (_empty(refresh) || _expired(refresh)) {
        await _clearForGeneration(generation);
        return false;
      }
      if (generation != _generation) return false;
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
      if (_expired(effectiveRefresh)) {
        await _clearForGeneration(generation);
        return false;
      }
      await withSessionLock(() async {
        final stored = await _readPair();
        if (generation != _generation) return;
        if (stored != _ownedPair) {
          _forgetSession();
          return;
        }
        await _savePair(access!, effectiveRefresh, loginId: _loginId);
      });
      if (generation != _generation) return false;
      _session = _session.copyWith(
        accessToken: access,
        refreshToken: effectiveRefresh,
      );
      _scheduleExpiry();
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
    var pair = (_session.accessToken, _session.refreshToken);
    _forgetSession();
    try {
      await withSessionLock(() async {
        final stored = await _readPair();
        if (stored == _ownedPair ||
            (_loginId != null &&
                await _secureStorage.getLoginId() == _loginId)) {
          pair = stored;
          await _secureStorage.clearTokens();
        }
        _ownedPair = (null, null);
        _loginId = null;
      });
    } catch (_) {
      // Still attempt server logout if local secure storage is unavailable.
    }
    if (_empty(pair.$2) || _authApiService == null) return;
    try {
      await _api.logout(refreshToken: pair.$2!, accessToken: pair.$1);
    } catch (_) {
      // Local logout remains effective when the endpoint is unavailable.
    }
  }

  void _forgetSession() {
    ++_generation;
    _expiryTimer?.cancel();
    _isRestoringSession = false;
    _restoreErrorMessage = null;
    _session = const AuthSession.unauthenticated();
    notifyListeners();
  }

  Future<void> clearSession() async {
    _forgetSession();
    try {
      await withSessionLock(() async {
        if (await _readPair() == _ownedPair) await _secureStorage.clearTokens();
        _ownedPair = (null, null);
        _loginId = null;
      });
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
    final userMap = responseData?['user'] is Map<String, dynamic>
        ? responseData!['user'] as Map<String, dynamic>
        : null;
    if (!_profileBelongsToScope(userMap) || _expired(refresh)) {
      throw const FormatException(
        'Authentication did not establish a current session for this organization.',
      );
    }
    await withSessionLock(() async {
      if (generation != _generation) return;
      await _savePair(access!, refresh!);
    });
    if (generation != _generation) return;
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
    _scheduleExpiry();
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
    if (generation != _generation) return;
    await clearSession();
  }
}

extension<T> on List<T> {
  T? get firstOrNull => isEmpty ? null : first;
}
