import '../network/api_client.dart';
import 'organization_model.dart';
import 'splash_organization.dart'
    if (dart.library.js_interop) 'splash_organization_web.dart';

class OrganizationApiService {
  const OrganizationApiService({required this.apiClient});

  final ApiClient apiClient;

  Future<OrganizationSummary?> fetchBySlug(String slug) async {
    final query = {'slug': slug};
    final initial = takeSplashOrganization(
      apiClient.buildUri('/organizations/', queryParameters: query),
    );
    if (initial != null && initial.slug == slug) return initial;

    final raw = await apiClient.get(
      '/organizations/',
      queryParameters: query,
      includeAuth: false,
      allowAuthRetry: false,
    );
    for (final item in _extractList(raw)) {
      final org = OrganizationSummary.fromJson(item);
      if (org.slug == slug) return org;
    }
    return null;
  }

  Future<List<OrganizationSummary>> fetchOrganizations({String? search}) async {
    final trimmedSearch = search?.trim() ?? '';
    final raw = await apiClient.get(
      '/organizations/',
      queryParameters: trimmedSearch.isEmpty
          ? null
          : <String, String>{'search': trimmedSearch},
      includeAuth: false,
      allowAuthRetry: false,
    );

    final items = _extractList(raw);
    return List<OrganizationSummary>.unmodifiable(
      items.map(OrganizationSummary.fromJson),
    );
  }
}

List<Map<String, dynamic>> _extractList(dynamic raw) {
  if (raw is List) {
    return raw
        .whereType<Map>()
        .map((item) => Map<String, dynamic>.from(item))
        .toList(growable: false);
  }
  if (raw is Map) {
    final data = raw['data'];
    if (data is List) {
      return data
          .whereType<Map>()
          .map((item) => Map<String, dynamic>.from(item))
          .toList(growable: false);
    }
    final results = raw['results'];
    if (results is List) {
      return results
          .whereType<Map>()
          .map((item) => Map<String, dynamic>.from(item))
          .toList(growable: false);
    }
  }
  throw const FormatException('Invalid organization list response.');
}
