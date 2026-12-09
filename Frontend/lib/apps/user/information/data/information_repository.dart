import '../../../../core/models/paginated_response.dart';
import '../models/information_models.dart';

abstract class InformationRepository {
  Future<PaginatedResponse<InformationPage>> fetchPages({
    required String organizationSlug,
    int page = 1,
    int pageSize = 20,
  });

  Future<InformationPage> fetchPage(
    String slug, {
    required String organizationSlug,
  });

  Future<PaginatedResponse<InformationFAQ>> fetchFaqs({
    required String organizationSlug,
    int page = 1,
    int pageSize = 20,
    String? category,
  });

  Future<PaginatedResponse<PublicAnnouncement>> fetchAnnouncements({
    required String organizationSlug,
    int page = 1,
    int pageSize = 20,
  });

  Future<List<PublicRiskDisclosure>> fetchRiskDisclosures({
    required String organizationSlug,
  });
}
