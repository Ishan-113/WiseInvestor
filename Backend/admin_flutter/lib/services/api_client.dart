import 'dart:convert';
import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

class ApiException implements Exception {
  final String message;
  final int statusCode;

  ApiException(this.message, [this.statusCode = 0]);

  @override
  String toString() => message;
}

class PaginatedList {
  final List<Map<String, dynamic>> items;
  final int count;
  final int currentPage;
  final int totalPages;

  const PaginatedList({
    required this.items,
    required this.count,
    required this.currentPage,
    required this.totalPages,
  });
}

class AdminApiClient extends ChangeNotifier {
  String _baseUrl = _defaultBaseUrl();
  String? _accessToken;
  String? _refreshToken;
  Map<String, dynamic>? _currentUser;

  String get baseUrl => _baseUrl;
  bool get isAuthenticated => _accessToken != null && _currentUser != null;
  Map<String, dynamic>? get currentUser => _currentUser;

  bool get isPlatformSuperAdmin =>
      _currentUser?['is_platform_admin'] == true;

  String get userDisplayName {
    final full = (_currentUser?['full_name'] ?? '').toString().trim();
    if (full.isNotEmpty) return full;
    return (_currentUser?['email'] ?? 'Admin').toString();
  }

  String get userEmail => (_currentUser?['email'] ?? '').toString();

  static String _defaultBaseUrl() {
    if (kIsWeb) {
      final uri = Uri.base;
      if (uri.port == 8000 || uri.scheme == 'https') {
        return uri.origin;
      }
      return 'http://127.0.0.1:8000';
    }
    if (defaultTargetPlatform == TargetPlatform.android) {
      return 'http://10.0.2.2:8000';
    }
    return 'http://127.0.0.1:8000';
  }

  void setBaseUrl(String url) {
    final trimmed = url.trim().replaceAll(RegExp(r'/+$'), '');
    if (trimmed.isNotEmpty) {
      _baseUrl = trimmed;
      notifyListeners();
    }
  }

  Uri _buildUri(String path, [Map<String, String>? query]) {
    final normalizedPath = path.startsWith('/') ? path : '/$path';
    final raw = '$_baseUrl$normalizedPath';
    final uri = Uri.parse(raw);
    if (query == null || query.isEmpty) return uri;
    return uri.replace(
      queryParameters: {
        ...uri.queryParameters,
        ...query,
      },
    );
  }

  Map<String, String> _headers({bool auth = true}) {
    final headers = <String, String>{
      'Content-Type': 'application/json',
      'Accept': 'application/json',
    };
    if (auth && _accessToken != null) {
      headers['Authorization'] = 'Bearer $_accessToken';
    }
    return headers;
  }

  dynamic _decodeBody(http.Response res) {
    if (res.body.isEmpty) return <String, dynamic>{};
    try {
      return jsonDecode(res.body);
    } catch (_) {
      return {'detail': res.body};
    }
  }

  String _extractError(dynamic body, int statusCode) {
    if (body is Map<String, dynamic>) {
      if (body['message'] is String && (body['message'] as String).isNotEmpty) {
        return body['message'] as String;
      }
      if (body['detail'] is String && (body['detail'] as String).isNotEmpty) {
        return body['detail'] as String;
      }
      if (body['errors'] is Map) {
        final errs = body['errors'] as Map;
        if (errs.isNotEmpty) {
          final first = errs.values.first;
          if (first is List && first.isNotEmpty) return first.first.toString();
          return first.toString();
        }
      }
    }
    return 'Request failed ($statusCode)';
  }

  Future<bool> _tryRefresh() async {
    if (_refreshToken == null) return false;
    final res = await http.post(
      _buildUri('/api/v1/auth/token/refresh/'),
      headers: _headers(auth: false),
      body: jsonEncode({'refresh': _refreshToken}),
    );
    if (res.statusCode >= 200 && res.statusCode < 300) {
      final decoded = _decodeBody(res);
      final data =
          decoded is Map<String, dynamic> ? decoded['data'] ?? decoded : null;
      if (data is Map<String, dynamic> && data['access'] is String) {
        _accessToken = data['access'] as String;
        if (data['refresh'] is String) {
          _refreshToken = data['refresh'] as String;
        }
        return true;
      }
    }
    return false;
  }

  Future<dynamic> request(
    String method,
    String path, {
    Map<String, String>? query,
    Object? body,
    bool auth = true,
    bool allowRetry = true,
  }) async {
    final uri = _buildUri(path, query);
    final encoded = body == null ? null : jsonEncode(body);
    late http.Response res;

    switch (method.toUpperCase()) {
      case 'GET':
        res = await http.get(uri, headers: _headers(auth: auth));
        break;
      case 'POST':
        res = await http.post(uri, headers: _headers(auth: auth), body: encoded);
        break;
      case 'PATCH':
        res = await http.patch(uri, headers: _headers(auth: auth), body: encoded);
        break;
      case 'PUT':
        res = await http.put(uri, headers: _headers(auth: auth), body: encoded);
        break;
      case 'DELETE':
        res = await http.delete(uri, headers: _headers(auth: auth));
        break;
      default:
        throw ApiException('Unsupported HTTP method: $method');
    }

    if (res.statusCode == 401 && auth && allowRetry) {
      final refreshed = await _tryRefresh();
      if (refreshed) {
        return request(
          method,
          path,
          query: query,
          body: body,
          auth: auth,
          allowRetry: false,
        );
      }
      _accessToken = null;
      _refreshToken = null;
      _currentUser = null;
      notifyListeners();
    }

    final decoded = _decodeBody(res);
    if (res.statusCode < 200 || res.statusCode >= 300) {
      throw ApiException(_extractError(decoded, res.statusCode), res.statusCode);
    }
    return decoded;
  }

  Future<void> login(String email, String password) async {
    final res = await request(
      'POST',
      '/api/v1/auth/login/',
      auth: false,
      body: {'email': email.trim(), 'password': password},
    );
    final data = res['data'] as Map<String, dynamic>? ?? {};
    final tokens = data['tokens'] as Map<String, dynamic>? ?? {};
    _accessToken = tokens['access']?.toString();
    _refreshToken = tokens['refresh']?.toString();
    _currentUser = data['user'] as Map<String, dynamic>?;
    if (_accessToken == null || _currentUser == null) {
      throw ApiException('Unexpected login response payload.');
    }
    notifyListeners();
  }

  Future<void> logout() async {
    try {
      if (_refreshToken != null) {
        await request(
          'POST',
          '/api/v1/auth/logout/',
          body: {'refresh': _refreshToken},
          allowRetry: false,
        );
      }
    } catch (_) {
      // Clear local session regardless of server revoke status.
    } finally {
      _accessToken = null;
      _refreshToken = null;
      _currentUser = null;
      notifyListeners();
    }
  }

  Future<Map<String, dynamic>> checkHealth() async {
    final res = await request('GET', '/api/v1/health/', auth: false);
    return Map<String, dynamic>.from(res as Map);
  }

  Future<List<Map<String, dynamic>>> fetchOrganizations({String search = ''}) async {
    final query = <String, String>{'page_size': '100'};
    if (search.trim().isNotEmpty) query['search'] = search.trim();
    final res = await request('GET', '/api/v1/admin/organizations/', query: query);
    return _extractList(res);
  }

  Future<Map<String, dynamic>> fetchOrganizationDetail(int orgId) async {
    final res = await request('GET', '/api/v1/admin/organizations/$orgId/');
    return Map<String, dynamic>.from((res['data'] ?? res) as Map);
  }

  Future<Map<String, dynamic>> createOrganization(Map<String, dynamic> payload) async {
    final res = await request('POST', '/api/v1/admin/organizations/', body: payload);
    return Map<String, dynamic>.from((res['data'] ?? res) as Map);
  }

  Future<Map<String, dynamic>> updateOrganization(
    int orgId,
    Map<String, dynamic> payload,
  ) async {
    final res = await request('PATCH', '/api/v1/admin/organizations/$orgId/', body: payload);
    return Map<String, dynamic>.from((res['data'] ?? res) as Map);
  }

  Future<List<Map<String, dynamic>>> fetchOrganizationMembers(int orgId) async {
    final res = await request(
      'GET',
      '/api/v1/admin/organizations/$orgId/members/',
      query: {'page_size': '100'},
    );
    return _extractList(res);
  }

  Future<void> upsertOrganizationMember(
    int orgId,
    Map<String, dynamic> payload,
  ) async {
    await request(
      'POST',
      '/api/v1/admin/organizations/$orgId/members/',
      body: payload,
    );
  }

  Future<void> updateOrganizationMember(
    int orgId,
    int userId,
    Map<String, dynamic> payload,
  ) async {
    await request(
      'PATCH',
      '/api/v1/admin/organizations/$orgId/members/$userId/',
      body: payload,
    );
  }

  Future<void> removeOrganizationMember(int orgId, int userId) async {
    await request(
      'DELETE',
      '/api/v1/admin/organizations/$orgId/members/$userId/',
    );
  }

  Future<List<Map<String, dynamic>>> fetchBrokers({int? organizationId}) async {
    final query = <String, String>{};
    if (organizationId != null) {
      query['organization_id'] = organizationId.toString();
    }
    final res = await request('GET', '/api/v1/admin/brokers/', query: query);
    return _extractList(res);
  }

  Future<PaginatedList> fetchUsersPaginated({
    int? organizationId,
    String search = '',
    String role = '',
    int page = 1,
    int pageSize = 20,
  }) async {
    final query = <String, String>{
      'page': page.toString(),
      'page_size': pageSize.toString(),
    };
    if (organizationId != null) query['organization_id'] = organizationId.toString();
    if (search.trim().isNotEmpty) query['search'] = search.trim();
    if (role.trim().isNotEmpty) query['role'] = role.trim();
    final res = await request('GET', '/api/v1/admin/users/', query: query);
    return _extractPaginated(res);
  }

  Future<List<Map<String, dynamic>>> fetchUsers({
    int? organizationId,
    String search = '',
    String role = '',
  }) async {
    final page = await fetchUsersPaginated(
      organizationId: organizationId,
      search: search,
      role: role,
      pageSize: 100,
    );
    return page.items;
  }

  Future<void> toggleUserActive(
    int userId, {
    int? organizationId,
    required bool isActive,
  }) async {
    final query = <String, String>{};
    if (organizationId != null) query['organization_id'] = organizationId.toString();
    await request(
      'POST',
      '/api/v1/admin/users/$userId/toggle-active/',
      query: query,
      body: {'is_active': isActive},
    );
  }

  Future<List<Map<String, dynamic>>> fetchExchanges({int? organizationId}) async {
    final query = <String, String>{};
    if (organizationId != null) query['organization_id'] = organizationId.toString();
    final res = await request('GET', '/api/v1/instruments/exchanges/', query: query);
    return _extractList(res);
  }

  Future<List<Map<String, dynamic>>> fetchInstruments({int? organizationId}) async {
    final query = <String, String>{'page_size': '50'};
    if (organizationId != null) query['organization_id'] = organizationId.toString();
    final res = await request('GET', '/api/v1/instruments/', query: query);
    return _extractList(res);
  }

  Future<List<Map<String, dynamic>>> fetchSubscriptionPlans({int? organizationId}) async {
    final query = <String, String>{};
    if (organizationId != null) query['organization_id'] = organizationId.toString();
    final res = await request('GET', '/api/v1/subscriptions/plans/', query: query);
    return _extractList(res);
  }

  Future<List<Map<String, dynamic>>> fetchDisclosures({int? organizationId}) async {
    final query = <String, String>{};
    if (organizationId != null) query['organization_id'] = organizationId.toString();
    final res = await request('GET', '/api/v1/config/disclosures/', query: query);
    return _extractList(res);
  }

  Future<List<Map<String, dynamic>>> fetchRecommendations({int? organizationId}) async {
    final query = <String, String>{'page_size': '50'};
    if (organizationId != null) query['organization_id'] = organizationId.toString();
    final res = await request('GET', '/api/v1/admin/recommendations/', query: query);
    return _extractList(res);
  }

  Future<List<Map<String, dynamic>>> fetchResearchArticles({int? organizationId}) async {
    final query = <String, String>{'page_size': '50'};
    if (organizationId != null) query['organization_id'] = organizationId.toString();
    final res = await request('GET', '/api/v1/research/', query: query);
    return _extractList(res);
  }

  Future<List<Map<String, dynamic>>> fetchAuditLogs({int? organizationId}) async {
    final query = <String, String>{'page_size': '50'};
    if (organizationId != null) query['organization_id'] = organizationId.toString();
    final res = await request('GET', '/api/v1/admin/audit-logs/', query: query);
    return _extractList(res);
  }

  Future<List<Map<String, dynamic>>> fetchSettings({int? organizationId}) async {
    final query = <String, String>{
      if (organizationId != null) 'organization_id': organizationId.toString(),
      if (organizationId == null) 'include_all': 'true',
    };
    final res = await request('GET', '/api/v1/admin/settings/', query: query);
    return _extractList(res);
  }

  Future<void> upsertSetting({
    int? organizationId,
    required String settingKey,
    required dynamic settingValue,
  }) async {
    final query = <String, String>{};
    if (organizationId != null) query['organization_id'] = organizationId.toString();
    await request(
      'PUT',
      '/api/v1/admin/settings/',
      query: query,
      body: {
        'setting_key': settingKey,
        'setting_value': settingValue,
      },
    );
  }

  PaginatedList _extractPaginated(dynamic res) {
    final items = _extractList(res);
    if (res is Map) {
      return PaginatedList(
        items: items,
        count: (res['count'] as int?) ?? items.length,
        currentPage: (res['current_page'] as int?) ?? 1,
        totalPages: (res['total_pages'] as int?) ?? 1,
      );
    }
    return PaginatedList(
      items: items,
      count: items.length,
      currentPage: 1,
      totalPages: 1,
    );
  }

  List<Map<String, dynamic>> _extractList(dynamic res) {
    if (res is List) {
      return res.whereType<Map>().map((e) => Map<String, dynamic>.from(e)).toList();
    }
    if (res is Map) {
      final candidates = res['results'] ?? res['data'];
      if (candidates is List) {
        return candidates
            .whereType<Map>()
            .map((e) => Map<String, dynamic>.from(e))
            .toList();
      }
      if (candidates is Map && candidates['results'] is List) {
        return (candidates['results'] as List)
            .whereType<Map>()
            .map((e) => Map<String, dynamic>.from(e))
            .toList();
      }
    }
    return const [];
  }
}
