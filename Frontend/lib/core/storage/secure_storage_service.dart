import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// Persists authentication tokens using platform secure storage.
class SecureStorageService {
  SecureStorageService({
    FlutterSecureStorage? storage,
    Map<String, String>? initialValues,
    String namespace = '',
  }) : _storage = storage ?? const FlutterSecureStorage(),
       _memory = initialValues,
       _namespace = namespace.isEmpty ? '' : '${namespace}_';

  final FlutterSecureStorage _storage;
  final Map<String, String>? _memory;
  final String _namespace;

  String get _accessTokenKey => '${_namespace}wise_investor_access_token';
  String get _refreshTokenKey => '${_namespace}wise_investor_refresh_token';

  String get _loginKey => '${_namespace}wise_investor_login_id';

  Future<String?> getLoginId() => _memory != null
      ? Future.value(_memory[_loginKey])
      : _storage.read(key: _loginKey);

  Future<void> saveTokens({
    String? loginId,
    required String accessToken,
    required String refreshToken,
  }) async {
    if (_memory != null) {
      if (loginId == null) {
        _memory.remove(_loginKey);
      } else {
        _memory[_loginKey] = loginId;
      }
      _memory[_accessTokenKey] = accessToken;
      _memory[_refreshTokenKey] = refreshToken;
      return;
    }

    try {
      await _storage.delete(key: _loginKey);
      await _storage.write(key: _accessTokenKey, value: accessToken);
      await _storage.write(key: _refreshTokenKey, value: refreshToken);
      if (loginId != null) await _storage.write(key: _loginKey, value: loginId);
    } catch (_) {
      await clearTokens();
      rethrow;
    }
  }

  Future<String?> getAccessToken() => _memory != null
      ? Future.value(_memory[_accessTokenKey])
      : _storage.read(key: _accessTokenKey);

  Future<String?> getRefreshToken() => _memory != null
      ? Future.value(_memory[_refreshTokenKey])
      : _storage.read(key: _refreshTokenKey);

  Future<void> clearTokens() async {
    if (_memory != null) {
      _memory.remove(_loginKey);
      _memory.remove(_accessTokenKey);
      _memory.remove(_refreshTokenKey);
      return;
    }
    Object? failure;
    try {
      await _storage.delete(key: _accessTokenKey);
    } catch (error) {
      failure = error;
    }
    try {
      await _storage.delete(key: _refreshTokenKey);
    } catch (error) {
      failure ??= error;
    }
    try {
      await _storage.delete(key: _loginKey);
    } catch (error) {
      failure ??= error;
    }
    if (failure != null) throw failure;
  }
}
