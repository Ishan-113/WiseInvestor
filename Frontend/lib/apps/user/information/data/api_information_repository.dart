import '../../../../core/models/paginated_response.dart';
import '../../../../core/network/api_client.dart';
import '../../shared/api_parsing.dart';
import '../models/information_models.dart';
import 'information_repository.dart';

class ApiInformationRepository implements InformationRepository {
  const ApiInformationRepository({required this.apiClient});

  final ApiClient apiClient;

  @override
  Future<PaginatedResponse<InformationPage>> fetchPages({
    required String organizationSlug,
    int page = 1,
    int pageSize = 20,
  }) async {
    final orgSlug = _requireOrganizationSlug(organizationSlug);
    final raw = await apiClient.get(
      'information/pages/',
      queryParameters: <String, String>{
        ..._paginationQuery(page, pageSize),
        'organization_slug': orgSlug,
      },
      includeAuth: false,
    );
    return _parsePaginated(raw, InformationPage.fromJson);
  }

  @override
  Future<InformationPage> fetchPage(
    String slug, {
    required String organizationSlug,
  }) async {
    final orgSlug = _requireOrganizationSlug(organizationSlug);
    final raw = await apiClient.get(
      'information/pages/${Uri.encodeComponent(slug)}/',
      queryParameters: <String, String>{'organization_slug': orgSlug},
      includeAuth: false,
    );
    return InformationPage.fromJson(ApiParsing.asMap(raw));
  }

  @override
  Future<PaginatedResponse<InformationFAQ>> fetchFaqs({
    required String organizationSlug,
    int page = 1,
    int pageSize = 20,
    String? category,
  }) async {
    final orgSlug = _requireOrganizationSlug(organizationSlug);
    final query = <String, String>{
      ..._paginationQuery(page, pageSize),
      'organization_slug': orgSlug,
    };
    final normalizedCategory = category?.trim() ?? '';
    if (normalizedCategory.isNotEmpty) {
      query['category'] = normalizedCategory;
    }
    final raw = await apiClient.get(
      'information/faqs/',
      queryParameters: query,
      includeAuth: false,
    );
    return _parsePaginated(raw, InformationFAQ.fromJson);
  }

  @override
  Future<PaginatedResponse<PublicAnnouncement>> fetchAnnouncements({
    required String organizationSlug,
    int page = 1,
    int pageSize = 20,
  }) async {
    final orgSlug = _requireOrganizationSlug(organizationSlug);
    final raw = await apiClient.get(
      'information/announcements/',
      queryParameters: <String, String>{
        ..._paginationQuery(page, pageSize),
        'organization_slug': orgSlug,
      },
      includeAuth: false,
    );
    return _parsePaginated(raw, PublicAnnouncement.fromJson);
  }

  @override
  Future<List<PublicRiskDisclosure>> fetchRiskDisclosures({
    required String organizationSlug,
  }) async {
    final orgSlug = _requireOrganizationSlug(organizationSlug);
    final raw = await apiClient.get(
      'information/risk-disclosure/',
      queryParameters: <String, String>{'organization_slug': orgSlug},
      includeAuth: false,
    );
    if (raw is! List) {
      throw const FormatException('Risk disclosure response must be a list.');
    }
    return List<PublicRiskDisclosure>.unmodifiable(
      raw.map((item) => PublicRiskDisclosure.fromJson(ApiParsing.asMap(item))),
    );
  }
}

String _requireOrganizationSlug(String organizationSlug) {
  final trimmed = organizationSlug.trim();
  if (trimmed.isEmpty) {
    throw ArgumentError.value(
      organizationSlug,
      'organizationSlug',
      'An organization slug is required.',
    );
  }
  return trimmed;
}

Map<String, String> _paginationQuery(int page, int pageSize) {
  if (page < 1 || pageSize < 1) {
    throw ArgumentError('Page and page size must be positive.');
  }
  return <String, String>{
    'page': page.toString(),
    'page_size': pageSize.toString(),
  };
}

PaginatedResponse<T> _parsePaginated<T>(
  dynamic raw,
  T Function(Map<String, dynamic>) fromJson,
) {
  final response = ApiParsing.asMap(raw);
  if (response['success'] != true ||
      response['count'] is! int ||
      response['results'] is! List) {
    throw const FormatException('Invalid paginated information response.');
  }
  return PaginatedResponse<T>.fromJson(response, fromJson);
}
