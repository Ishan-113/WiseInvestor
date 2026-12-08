import '../../../../core/models/paginated_response.dart';
import '../models/information_models.dart';

abstract class InformationRepository {
  Future<PaginatedResponse<InformationPage>> fetchPages({
    int page = 1,
    int pageSize = 20,
  });

  Future<InformationPage> fetchPage(String slug);

  Future<PaginatedResponse<InformationFAQ>> fetchFaqs({
    int page = 1,
    int pageSize = 20,
    String? category,
  });

  Future<PaginatedResponse<PublicAnnouncement>> fetchAnnouncements({
    int page = 1,
    int pageSize = 20,
  });

  Future<List<PublicRiskDisclosure>> fetchRiskDisclosures();
}
