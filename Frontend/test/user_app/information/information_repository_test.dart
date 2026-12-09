import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart' as http_testing;
import 'package:wise_investor/apps/user/information/data/api_information_repository.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/network/api_client.dart';
import 'package:wise_investor/core/network/api_exception.dart';

import '../../support/fake_auth_service.dart';

http.Response _jsonResponse(Object body, {int statusCode = 200}) {
  return http.Response(
    jsonEncode(body),
    statusCode,
    headers: const <String, String>{'content-type': 'application/json'},
  );
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test(
    'loads organization-scoped public information contracts without sending auth credentials',
    () async {
      final requests = <http.Request>[];
      final auth = FakeAuthService(
        initialSession: FakeAuthService.authenticatedSession(),
      );
      final apiClient = ApiClient(
        config: const AppConfig(
          environment: AppEnvironment.development,
          flavor: AppFlavor.user,
          apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
        ),
        authService: auth,
        client: http_testing.MockClient((request) async {
          requests.add(request);
          final page = <String, dynamic>{
            'slug': 'about',
            'version': 1,
            'title': 'About',
            'summary': 'Summary',
            'organization_id': 11,
            'organization_slug': 'alpha-capital',
            'organization_name': 'Alpha Capital',
            'content_blocks': <Map<String, dynamic>>[
              <String, dynamic>{'type': 'paragraph', 'text': 'Body'},
            ],
            'published_at': '2026-01-01T00:00:00Z',
            'updated_at': '2026-01-01T00:00:00Z',
            'effective_from': null,
            'display_order': 0,
          };
          if (request.url.path.endsWith('/information/pages/about/')) {
            return _jsonResponse(<String, dynamic>{
              'success': true,
              'data': page,
            });
          }
          if (request.url.path.endsWith('/information/pages/')) {
            return _jsonResponse(<String, dynamic>{
              'success': true,
              'count': 1,
              'total_pages': 1,
              'current_page': 1,
              'next': null,
              'previous': null,
              'results': <Map<String, dynamic>>[page],
            });
          }
          if (request.url.path.endsWith('/information/faqs/')) {
            return _jsonResponse(<String, dynamic>{
              'success': true,
              'count': 1,
              'total_pages': 1,
              'current_page': 1,
              'next': null,
              'previous': null,
              'results': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 3,
                  'question': 'Question?',
                  'answer': 'Answer',
                  'category': 'General',
                  'display_order': 0,
                  'organization_id': 11,
                  'organization_slug': 'alpha-capital',
                  'organization_name': 'Alpha Capital',
                  'published_at': '2026-01-01T00:00:00Z',
                },
              ],
            });
          }
          if (request.url.path.endsWith('/information/announcements/')) {
            return _jsonResponse(<String, dynamic>{
              'success': true,
              'count': 1,
              'total_pages': 1,
              'current_page': 1,
              'next': null,
              'previous': null,
              'results': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 9,
                  'title': 'Announcement',
                  'summary': 'Summary',
                  'content_blocks': <Map<String, dynamic>>[
                    <String, dynamic>{'type': 'paragraph', 'text': 'Details'},
                  ],
                  'organization_id': 11,
                  'organization_slug': 'alpha-capital',
                  'organization_name': 'Alpha Capital',
                  'published_at': '2026-01-01T00:00:00Z',
                  'expires_at': null,
                  'display_order': 0,
                },
              ],
            });
          }
          if (request.url.path.endsWith('/information/risk-disclosure/')) {
            return _jsonResponse(<String, dynamic>{
              'success': true,
              'data': <Map<String, dynamic>>[
                <String, dynamic>{
                  'version': '1.0',
                  'title': 'Disclosure',
                  'content': 'Risk text',
                  'document_reference': 'DISC-1',
                  'effective_from': '2026-01-01',
                  'organization_id': 11,
                  'organization_slug': 'alpha-capital',
                  'organization_name': 'Alpha Capital',
                },
              ],
            });
          }
          return _jsonResponse(<String, dynamic>{
            'detail': 'Not found',
          }, statusCode: 404);
        }),
      );
      final repository = ApiInformationRepository(apiClient: apiClient);

      final pages = await repository.fetchPages(
        organizationSlug: 'alpha-capital',
        page: 2,
        pageSize: 10,
      );
      final page = await repository.fetchPage(
        'about',
        organizationSlug: 'alpha-capital',
      );
      final faqs = await repository.fetchFaqs(
        organizationSlug: 'alpha-capital',
        category: 'General',
      );
      final announcements = await repository.fetchAnnouncements(
        organizationSlug: 'alpha-capital',
      );
      final disclosures = await repository.fetchRiskDisclosures(
        organizationSlug: 'alpha-capital',
      );

      expect(pages.results.single.slug, 'about');
      expect(pages.results.single.organizationSlug, 'alpha-capital');
      expect(page.contentBlocks.single.text, 'Body');
      expect(faqs.results.single.question, 'Question?');
      expect(announcements.results.single.title, 'Announcement');
      expect(disclosures.single.version, '1.0');
      expect(requests, hasLength(5));
      expect(
        requests.every(
          (request) => !request.headers.containsKey('authorization'),
        ),
        isTrue,
      );
      expect(requests.map((request) => request.method), everyElement('GET'));
      expect(requests.map((request) => request.url.path), <String>[
        '/api/v1/information/pages/',
        '/api/v1/information/pages/about/',
        '/api/v1/information/faqs/',
        '/api/v1/information/announcements/',
        '/api/v1/information/risk-disclosure/',
      ]);
      expect(requests.first.url.queryParameters, <String, String>{
        'page': '2',
        'page_size': '10',
        'organization_slug': 'alpha-capital',
      });
      expect(
        requests.every(
          (request) =>
              request.url.queryParameters['organization_slug'] ==
              'alpha-capital',
        ),
        isTrue,
      );
      expect(requests[2].url.queryParameters['category'], 'General');
      expect(
        requests.every(
          (request) => request.url.path.startsWith('/api/v1/information/'),
        ),
        isTrue,
      );
    },
  );

  test('rejects empty organizationSlug before issuing HTTP requests', () async {
    var called = false;
    final apiClient = ApiClient(
      config: const AppConfig(
        environment: AppEnvironment.development,
        flavor: AppFlavor.user,
        apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
      ),
      authService: FakeAuthService(),
      client: http_testing.MockClient((_) async {
        called = true;
        return _jsonResponse(<String, dynamic>{});
      }),
    );
    final repository = ApiInformationRepository(apiClient: apiClient);

    await expectLater(
      () => repository.fetchPages(organizationSlug: '   '),
      throwsArgumentError,
    );
    await expectLater(
      () => repository.fetchPage('about-us', organizationSlug: ''),
      throwsArgumentError,
    );
    await expectLater(
      () => repository.fetchFaqs(organizationSlug: ''),
      throwsArgumentError,
    );
    await expectLater(
      () => repository.fetchAnnouncements(organizationSlug: ''),
      throwsArgumentError,
    );
    await expectLater(
      () => repository.fetchRiskDisclosures(organizationSlug: ''),
      throwsArgumentError,
    );
    expect(called, isFalse);
  });

  test('rejects malformed repository response shapes', () async {
    final apiClient = ApiClient(
      config: const AppConfig(
        environment: AppEnvironment.development,
        flavor: AppFlavor.user,
        apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
      ),
      authService: FakeAuthService(),
      client: http_testing.MockClient(
        (_) async =>
            _jsonResponse(<String, dynamic>{'success': true, 'data': {}}),
      ),
    );
    final repository = ApiInformationRepository(apiClient: apiClient);

    await expectLater(
      repository.fetchPages(organizationSlug: 'alpha-capital'),
      throwsFormatException,
    );
  });

  test(
    'preserves public API HTTP failures for the information error state',
    () async {
      final apiClient = ApiClient(
        config: const AppConfig(
          environment: AppEnvironment.development,
          flavor: AppFlavor.user,
          apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
        ),
        authService: FakeAuthService(),
        client: http_testing.MockClient(
          (_) async => _jsonResponse(<String, dynamic>{
            'success': false,
            'error': <String, dynamic>{
              'code': 'INTERNAL_SERVER_ERROR',
              'message': 'Server unavailable',
            },
          }, statusCode: 500),
        ),
      );
      final repository = ApiInformationRepository(apiClient: apiClient);

      await expectLater(
        repository.fetchPages(organizationSlug: 'alpha-capital'),
        throwsA(
          isA<ApiException>()
              .having((error) => error.statusCode, 'statusCode', 500)
              .having((error) => error.code, 'code', 'INTERNAL_SERVER_ERROR'),
        ),
      );
    },
  );
}
