import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:wise_investor/apps/user/account/widgets/help_support_section.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/apps/user/information/data/information_repository.dart';
import 'package:wise_investor/apps/user/information/models/information_models.dart';
import 'package:wise_investor/apps/user/information/screens/information_faq_screen.dart';
import 'package:wise_investor/apps/user/information/screens/information_hub_screen.dart';
import 'package:wise_investor/apps/user/information/screens/information_page_screen.dart';
import 'package:wise_investor/apps/user/information/widgets/information_screen_widgets.dart';
import 'package:wise_investor/apps/user/navigation/user_router.dart';
import 'package:wise_investor/apps/user/navigation/user_routes.dart';
import 'package:wise_investor/core/authentication/auth_session.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/models/paginated_response.dart';
import 'package:wise_investor/core/network/api_exception.dart';
import 'package:wise_investor/core/organizations/organization_context_controller.dart';
import 'package:wise_investor/core/organizations/organization_model.dart';

import '../../support/fake_auth_service.dart';

const OrganizationSummary _orgAlpha = OrganizationSummary(
  id: 1,
  name: 'Alpha Capital',
  slug: 'alpha-capital',
  code: 'ALPHA',
);

const OrganizationSummary _orgBeta = OrganizationSummary(
  id: 2,
  name: 'Beta Wealth',
  slug: 'beta-wealth',
  code: 'BETA',
);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
  });

  testWidgets(
    'information tab requires an organization selection and loads zero content without one',
    (tester) async {
      final repository = _FakeInformationRepository();
      final orgContext = OrganizationContextController(
        initialOrganizations: const <OrganizationSummary>[_orgAlpha, _orgBeta],
      );
      addTearDown(orgContext.dispose);

      final router = UserRouter(
        config: AppConfig.fromEnvironment(flavor: AppFlavor.user),
        authService: FakeAuthService(),
        informationRepository: repository,
        organizationContext: orgContext,
      );
      await tester.pumpWidget(_routerApp(router, UserRoutes.login));
      await tester.pumpAndSettle();

      await tester.tap(find.text('Information'));
      await tester.pumpAndSettle();

      expect(find.text('Select an organization'), findsOneWidget);
      expect(repository.requestedOrganizationSlugs, isEmpty);
    },
  );

  testWidgets(
    'selecting Org A opens Org A information hub without login and navigates all sections',
    (tester) async {
      final repository = _FakeInformationRepository()
        ..pagesByOrg['alpha-capital'] = const <InformationPage>[
          InformationPage(
            slug: 'about-us',
            title: 'About Alpha Capital',
            summary: 'Alpha about summary',
            version: 1,
            organizationSlug: 'alpha-capital',
            organizationName: 'Alpha Capital',
            contentBlocks: <InformationContentBlock>[
              InformationContentBlock(
                type: InformationContentBlockType.paragraph,
                text: 'Alpha Capital company overview.',
              ),
            ],
          ),
          InformationPage(
            slug: 'how-it-works',
            title: 'How Alpha Works',
            summary: 'Alpha workflow summary',
            version: 1,
            organizationSlug: 'alpha-capital',
            organizationName: 'Alpha Capital',
            contentBlocks: <InformationContentBlock>[
              InformationContentBlock(
                type: InformationContentBlockType.paragraph,
                text: 'Alpha Capital step-by-step workflow.',
              ),
            ],
          ),
          InformationPage(
            slug: 'help-support',
            title: 'Alpha Support Desk',
            summary: 'Alpha support summary',
            version: 1,
            organizationSlug: 'alpha-capital',
            organizationName: 'Alpha Capital',
            contentBlocks: <InformationContentBlock>[
              InformationContentBlock(
                type: InformationContentBlockType.paragraph,
                text: 'Contact alpha-support@example.com.',
              ),
            ],
          ),
        ]
        ..faqsByOrg['alpha-capital'] = const <InformationFAQ>[
          InformationFAQ(
            id: 1,
            question: 'How does Alpha onboard investors?',
            answer: 'Alpha onboarding takes two minutes.',
            category: 'Onboarding',
            displayOrder: 1,
            organizationSlug: 'alpha-capital',
          ),
        ]
        ..announcementsByOrg['alpha-capital'] = <PublicAnnouncement>[
          PublicAnnouncement(
            id: 8,
            title: 'Alpha Quarterly Desk Notice',
            summary: 'Alpha summary',
            organizationSlug: 'alpha-capital',
            organizationName: 'Alpha Capital',
            contentBlocks: const <InformationContentBlock>[
              InformationContentBlock(
                type: InformationContentBlockType.paragraph,
                text: 'Alpha announcement body.',
              ),
            ],
            publishedAt: DateTime.utc(2026, 12, 1),
          ),
        ]
        ..disclosuresByOrg['alpha-capital'] = <PublicRiskDisclosure>[
          PublicRiskDisclosure(
            version: '1.0',
            title: 'Alpha Risk Disclosure',
            content: 'Alpha specific market risk policy.',
            documentReference: 'ALPHA-RISK-1',
            effectiveFrom: DateTime.utc(2026, 1, 1),
            organizationSlug: 'alpha-capital',
          ),
        ];

      final orgContext = OrganizationContextController(
        initialOrganizations: const <OrganizationSummary>[_orgAlpha, _orgBeta],
      );
      addTearDown(orgContext.dispose);

      final router = UserRouter(
        config: AppConfig.fromEnvironment(flavor: AppFlavor.user),
        authService: FakeAuthService(),
        informationRepository: repository,
        organizationContext: orgContext,
      );
      await tester.pumpWidget(_routerApp(router, UserRoutes.login));
      await tester.pumpAndSettle();

      // 1. Select Alpha Capital on login screen.
      await tester.tap(find.byType(DropdownButtonFormField<String>).first);
      await tester.pumpAndSettle();
      await tester.tap(find.text('Alpha Capital').last);
      await tester.pumpAndSettle();

      // 2. Tap Information tab -> opens Alpha Capital's Information Hub without login.
      await tester.tap(find.text('Information'));
      await tester.pumpAndSettle();

      expect(find.text('Information Hub'), findsOneWidget);
      expect(find.text('About Alpha Capital'), findsOneWidget);
      expect(find.text('How Alpha Works'), findsOneWidget);
      expect(find.text('Alpha Support Desk'), findsOneWidget);
      expect(
        repository.requestedOrganizationSlugs,
        everyElement('alpha-capital'),
      );

      // 3. Navigate into About Us page and verify org context is preserved.
      await tester.ensureVisible(find.text('About Alpha Capital'));
      await tester.tap(find.text('About Alpha Capital'));
      await tester.pumpAndSettle();
      expect(find.text('Alpha Capital company overview.'), findsOneWidget);
      expect(find.text('Alpha Capital'), findsOneWidget);

      await tester.pageBack();
      await tester.pumpAndSettle();

      // 4. Navigate to FAQs, Announcements, and Risk Disclosure for Alpha Capital.
      await tester.ensureVisible(find.text('FAQs'));
      await tester.tap(find.text('FAQs'));
      await tester.pumpAndSettle();
      expect(find.text('How does Alpha onboard investors?'), findsOneWidget);

      await tester.pageBack();
      await tester.pumpAndSettle();

      await tester.ensureVisible(find.text('Announcements'));
      await tester.tap(find.text('Announcements'));
      await tester.pumpAndSettle();
      expect(find.text('Alpha Quarterly Desk Notice'), findsOneWidget);

      await tester.pageBack();
      await tester.pumpAndSettle();

      await tester.ensureVisible(find.text('Risk Disclosure'));
      await tester.tap(find.text('Risk Disclosure'));
      await tester.pumpAndSettle();
      expect(find.text('Alpha Risk Disclosure'), findsOneWidget);
      expect(find.text('Alpha specific market risk policy.'), findsOneWidget);

      // Returning back to Sign In tab still preserves Alpha Capital selection.
      await tester.pageBack();
      await tester.pumpAndSettle();
      await tester.tap(find.text('Sign In'));
      await tester.pumpAndSettle();
      expect(orgContext.selectedOrganization, _orgAlpha);
      expect(find.text('Alpha Capital'), findsOneWidget);
    },
  );

  testWidgets(
    'switching from Organization A to Organization B immediately clears stale A content',
    (tester) async {
      final orgBCompleter = Completer<PaginatedResponse<InformationPage>>();
      final repository = _FakeInformationRepository()
        ..pagesByOrg['alpha-capital'] = const <InformationPage>[
          InformationPage(
            slug: 'about-us',
            title: 'Alpha Exclusive Title',
            summary: 'Alpha exclusive summary',
            version: 1,
            contentBlocks: <InformationContentBlock>[],
          ),
        ]
        ..completersByOrg['beta-wealth'] = orgBCompleter;

      final orgContext = OrganizationContextController(
        initialOrganizations: const <OrganizationSummary>[_orgAlpha, _orgBeta],
        initialSelectedOrganization: _orgAlpha,
      );
      addTearDown(orgContext.dispose);

      await tester.pumpWidget(
        MaterialApp(
          theme: UserTheme.light,
          home: InformationHubScreen(
            repository: repository,
            organizationContext: orgContext,
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Alpha Exclusive Title'), findsOneWidget);

      // Switch to Beta Wealth while Beta response is still pending.
      await orgContext.selectOrganization(_orgBeta);
      await tester.pump();

      expect(find.text('Alpha Exclusive Title'), findsNothing);
      expect(find.text('Alpha exclusive summary'), findsNothing);
      expect(find.text('Loading information'), findsOneWidget);

      orgBCompleter.complete(
        _response(const <InformationPage>[
          InformationPage(
            slug: 'about-us',
            title: 'Beta Wealth Overview',
            summary: 'Beta exclusive summary',
            version: 1,
            contentBlocks: <InformationContentBlock>[],
          ),
        ]),
      );
      await tester.pumpAndSettle();

      expect(find.text('Beta Wealth Overview'), findsOneWidget);
      expect(find.text('Alpha Exclusive Title'), findsNothing);
    },
  );

  testWidgets('protected home route still presents login to a guest', (
    tester,
  ) async {
    final router = UserRouter(
      config: AppConfig.fromEnvironment(flavor: AppFlavor.user),
      authService: FakeAuthService(),
      informationRepository: _FakeInformationRepository(),
    );
    await tester.pumpWidget(_routerApp(router, UserRoutes.home));
    await tester.pumpAndSettle();

    expect(find.text('Sign in to your account'), findsOneWidget);
    expect(find.text('Portfolio Overview'), findsNothing);
  });

  testWidgets('information hub renders loading, empty and retry states', (
    tester,
  ) async {
    final repository = _FakeInformationRepository()
      ..pagesCompleter = Completer<PaginatedResponse<InformationPage>>();
    await tester.pumpWidget(
      MaterialApp(
        theme: UserTheme.light,
        home: InformationHubScreen(
          repository: repository,
          organization: _orgAlpha,
        ),
      ),
    );
    await tester.pump();
    expect(find.text('Loading information'), findsOneWidget);

    repository.pagesCompleter!.complete(_pageResponse());
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.text('No published information pages'), findsOneWidget);
    expect(find.text('Not published'), findsWidgets);

    final failingRepository = _FakeInformationRepository()
      ..pagesError = const ApiException(
        message: 'Unavailable',
        code: 'NETWORK_ERROR',
      );
    await tester.pumpWidget(
      MaterialApp(
        theme: UserTheme.light,
        home: InformationHubScreen(
          repository: failingRepository,
          organization: _orgAlpha,
        ),
      ),
    );
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.text('Information unavailable'), findsOneWidget);
    expect(
      find.textContaining(
        'Check the network connection and API server address',
      ),
      findsOneWidget,
    );
    await tester.tap(find.text('Retry'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 100));
    expect(failingRepository.pageListCalls, 2);
    expect(find.text('No published information pages'), findsOneWidget);
  });

  test(
    'HTTP information errors provide a safe status-specific explanation',
    () {
      expect(
        informationErrorDescription(
          const ApiException(message: 'Server failed', statusCode: 503),
        ),
        contains('HTTP 503'),
      );
    },
  );

  testWidgets('unpublished page and empty FAQ have explicit states', (
    tester,
  ) async {
    final repository = _FakeInformationRepository()
      ..pageError = const ApiException(message: 'Not found', statusCode: 404);
    await tester.pumpWidget(
      MaterialApp(
        theme: UserTheme.dark,
        home: InformationPageScreen(
          slug: 'about-us',
          title: 'About Us',
          repository: repository,
          organization: _orgAlpha,
        ),
      ),
    );
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.text('Content not published'), findsOneWidget);

    await tester.pumpWidget(
      MaterialApp(
        theme: UserTheme.light,
        home: InformationFaqScreen(
          repository: _FakeInformationRepository(),
          organization: _orgAlpha,
        ),
      ),
    );
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.text('No published FAQs'), findsOneWidget);
  });

  testWidgets(
    'Help & Support links to the organization-scoped public information hub',
    (tester) async {
      final authService = FakeAuthService(
        initialSession: const AuthSession(
          status: AuthStatus.authenticated,
          accessToken: 'token',
          refreshToken: 'refresh',
          role: 'USER',
          roles: <String>['USER'],
          user: <String, dynamic>{
            'id': 7,
            'email': 'member@example.com',
            'roles': <String>['USER'],
            'organizations': <Map<String, dynamic>>[
              <String, dynamic>{
                'organization_id': 1,
                'organization_name': 'Alpha Capital',
                'organization_slug': 'alpha-capital',
                'organization_code': 'ALPHA',
                'role_name': 'USER',
                'is_default': true,
              },
            ],
          },
        ),
      );
      final repository = _FakeInformationRepository();
      final router = UserRouter(
        config: AppConfig.fromEnvironment(flavor: AppFlavor.user),
        authService: authService,
        informationRepository: repository,
      );
      await tester.pumpWidget(
        MaterialApp(
          theme: UserTheme.light,
          home: const HelpSupportSection(),
          onGenerateRoute: router.onGenerateRoute,
          onUnknownRoute: router.onUnknownRoute,
        ),
      );
      await tester.tap(find.text('Information Hub'));
      await tester.pumpAndSettle();

      expect(find.text('Alpha Capital'), findsOneWidget);
      expect(find.text('Change'), findsNothing);
      expect(find.text('No published information pages'), findsOneWidget);
      expect(repository.requestedOrganizationSlugs, <String>['alpha-capital']);
    },
  );

  testWidgets(
    'InformationPageScreen omits Version text, hides Change on help-support, and renders bold/italic spans cleanly',
    (tester) async {
      final repository = _FakeInformationRepository()
        ..pagesByOrg['alpha-capital'] = <InformationPage>[
          InformationPage(
            slug: 'about-us',
            title: 'About Alpha Capital',
            summary: 'Alpha about summary',
            version: 3,
            effectiveFrom: DateTime.utc(2026, 3, 15),
            organizationSlug: 'alpha-capital',
            organizationName: 'Alpha Capital',
            contentBlocks: const <InformationContentBlock>[
              InformationContentBlock(
                type: InformationContentBlockType.heading,
                level: 2,
                text: 'Our **Mission**',
              ),
              InformationContentBlock(
                type: InformationContentBlockType.paragraph,
                text: 'Built for **disciplined** and *transparent* investing.',
              ),
            ],
          ),
          const InformationPage(
            slug: 'help-support',
            title: 'Alpha Support',
            summary: 'Support desk',
            version: 2,
            organizationSlug: 'alpha-capital',
            organizationName: 'Alpha Capital',
            contentBlocks: <InformationContentBlock>[
              InformationContentBlock(
                type: InformationContentBlockType.paragraph,
                text: 'Email support@alpha.test for assistance.',
              ),
            ],
          ),
        ]
        ..pagesByOrg['beta-wealth'] = const <InformationPage>[
          InformationPage(
            slug: 'about-us',
            title: 'About Beta Wealth',
            summary: 'Beta about summary',
            version: 4,
            organizationSlug: 'beta-wealth',
            organizationName: 'Beta Wealth',
            contentBlocks: <InformationContentBlock>[
              InformationContentBlock(
                type: InformationContentBlockType.paragraph,
                text: 'Beta wealth overview.',
              ),
            ],
          ),
        ];

      await tester.pumpWidget(
        MaterialApp(
          theme: UserTheme.light,
          home: InformationPageScreen(
            slug: 'about-us',
            title: 'About Us',
            repository: repository,
            organization: _orgAlpha,
            allowOrganizationChange: false,
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('About Alpha Capital'), findsOneWidget);
      expect(find.text('Alpha Capital'), findsOneWidget);
      expect(find.text('Effective 2026-03-15'), findsOneWidget);
      expect(find.textContaining('Version 3'), findsNothing);
      expect(find.textContaining('Draft Version'), findsNothing);
      expect(find.text('Change'), findsNothing);
      expect(
        find.text('Built for disciplined and transparent investing.'),
        findsOneWidget,
      );
      expect(find.textContaining('**'), findsNothing);

      // Verify help-support never renders Change button even with onSelectOrganization callback
      await tester.pumpWidget(
        MaterialApp(
          theme: UserTheme.light,
          home: InformationPageScreen(
            slug: 'help-support',
            title: 'Help & Support',
            repository: repository,
            organization: _orgAlpha,
            onSelectOrganization: () {},
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Alpha Support'), findsOneWidget);
      expect(find.text('Alpha Capital'), findsOneWidget);
      expect(find.text('Change'), findsNothing);
      expect(find.textContaining('Version 2'), findsNothing);

      // Verify Beta Wealth stays strictly isolated and also omits Version text
      await tester.pumpWidget(
        MaterialApp(
          theme: UserTheme.light,
          home: InformationPageScreen(
            slug: 'about-us',
            title: 'About Us',
            repository: repository,
            organization: _orgBeta,
            allowOrganizationChange: false,
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('About Beta Wealth'), findsOneWidget);
      expect(find.text('Beta wealth overview.'), findsOneWidget);
      expect(find.text('About Alpha Capital'), findsNothing);
      expect(find.textContaining('Version 4'), findsNothing);
    },
  );

  testWidgets('announcement card opens its native detail screen', (
    tester,
  ) async {
    final repository = _FakeInformationRepository()
      ..announcementsByOrg['alpha-capital'] = <PublicAnnouncement>[
        PublicAnnouncement(
          id: 8,
          title: 'Published announcement',
          summary: 'Approved summary',
          organizationId: 1,
          organizationSlug: 'alpha-capital',
          organizationName: 'Alpha Capital',
          contentBlocks: <InformationContentBlock>[
            InformationContentBlock(
              type: InformationContentBlockType.paragraph,
              text: 'Approved announcement details.',
            ),
          ],
          publishedAt: DateTime.utc(2026, 12, 1),
        ),
      ];
    final orgContext = OrganizationContextController(
      initialOrganizations: const <OrganizationSummary>[_orgAlpha],
      initialSelectedOrganization: _orgAlpha,
    );
    addTearDown(orgContext.dispose);

    final router = UserRouter(
      config: AppConfig.fromEnvironment(flavor: AppFlavor.user),
      authService: FakeAuthService(),
      informationRepository: repository,
      organizationContext: orgContext,
    );
    await tester.pumpWidget(
      _routerApp(router, UserRoutes.informationAnnouncements),
    );
    await tester.pumpAndSettle();
    expect(find.text('Published announcement'), findsOneWidget);

    await tester.tap(find.text('Published announcement'));
    await tester.pumpAndSettle();
    expect(find.text('Approved announcement details.'), findsOneWidget);
  });

  testWidgets('information hub respects light, dark and wide layouts', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(400, 900);
    tester.view.devicePixelRatio = 1;
    final repository = _FakeInformationRepository();

    for (final theme in <ThemeData>[UserTheme.light, UserTheme.dark]) {
      await tester.pumpWidget(
        MaterialApp(
          theme: theme,
          home: InformationHubScreen(
            repository: repository,
            organization: _orgAlpha,
          ),
        ),
      );
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 100));
      expect(find.text('Information Hub'), findsWidgets);
      expect(tester.takeException(), isNull);
    }

    tester.view.physicalSize = const Size(1440, 1000);
    await tester.pumpWidget(
      MaterialApp(
        theme: UserTheme.dark,
        home: InformationHubScreen(
          repository: repository,
          organization: _orgAlpha,
        ),
      ),
    );
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 100));
    expect(tester.takeException(), isNull);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
  });
}

MaterialApp _routerApp(UserRouter router, String initialRoute) {
  return MaterialApp(
    theme: UserTheme.light,
    initialRoute: initialRoute,
    onGenerateRoute: router.onGenerateRoute,
    onUnknownRoute: router.onUnknownRoute,
  );
}

PaginatedResponse<T> _response<T>(List<T> items) {
  return PaginatedResponse<T>(count: items.length, results: items);
}

PaginatedResponse<InformationPage> _pageResponse() =>
    _response(const <InformationPage>[]);

class _FakeInformationRepository implements InformationRepository {
  int pageListCalls = 0;
  Object? pagesError;
  Object? pageError;
  Completer<PaginatedResponse<InformationPage>>? pagesCompleter;
  final Map<String, Completer<PaginatedResponse<InformationPage>>>
  completersByOrg = <String, Completer<PaginatedResponse<InformationPage>>>{};
  final List<String> requestedOrganizationSlugs = <String>[];
  final Map<String, List<InformationPage>> pagesByOrg =
      <String, List<InformationPage>>{};
  final Map<String, List<InformationFAQ>> faqsByOrg =
      <String, List<InformationFAQ>>{};
  final Map<String, List<PublicAnnouncement>> announcementsByOrg =
      <String, List<PublicAnnouncement>>{};
  final Map<String, List<PublicRiskDisclosure>> disclosuresByOrg =
      <String, List<PublicRiskDisclosure>>{};

  @override
  Future<PaginatedResponse<InformationPage>> fetchPages({
    required String organizationSlug,
    int page = 1,
    int pageSize = 20,
  }) {
    pageListCalls++;
    requestedOrganizationSlugs.add(organizationSlug);
    if (completersByOrg.containsKey(organizationSlug)) {
      return completersByOrg[organizationSlug]!.future;
    }
    if (pagesCompleter != null) return pagesCompleter!.future;
    if (pagesError != null && pageListCalls == 1) {
      return Future<PaginatedResponse<InformationPage>>.error(pagesError!);
    }
    return Future<PaginatedResponse<InformationPage>>.value(
      _response(pagesByOrg[organizationSlug] ?? const <InformationPage>[]),
    );
  }

  @override
  Future<InformationPage> fetchPage(
    String slug, {
    required String organizationSlug,
  }) {
    requestedOrganizationSlugs.add(organizationSlug);
    if (pageError != null) {
      return Future<InformationPage>.error(pageError!);
    }
    final pages = pagesByOrg[organizationSlug] ?? const <InformationPage>[];
    for (final page in pages) {
      if (page.slug == slug) {
        return Future<InformationPage>.value(page);
      }
    }
    return Future<InformationPage>.value(
      InformationPage(
        slug: slug,
        title: 'About Us',
        summary: 'Approved summary',
        version: 1,
        organizationSlug: organizationSlug,
        contentBlocks: const <InformationContentBlock>[
          InformationContentBlock(
            type: InformationContentBlockType.paragraph,
            text: 'Approved content',
          ),
        ],
      ),
    );
  }

  @override
  Future<PaginatedResponse<InformationFAQ>> fetchFaqs({
    required String organizationSlug,
    int page = 1,
    int pageSize = 20,
    String? category,
  }) async {
    requestedOrganizationSlugs.add(organizationSlug);
    return _response(
      faqsByOrg[organizationSlug] ?? const <InformationFAQ>[],
    );
  }

  @override
  Future<PaginatedResponse<PublicAnnouncement>> fetchAnnouncements({
    required String organizationSlug,
    int page = 1,
    int pageSize = 20,
  }) async {
    requestedOrganizationSlugs.add(organizationSlug);
    return _response(
      announcementsByOrg[organizationSlug] ?? const <PublicAnnouncement>[],
    );
  }

  @override
  Future<List<PublicRiskDisclosure>> fetchRiskDisclosures({
    required String organizationSlug,
  }) async {
    requestedOrganizationSlugs.add(organizationSlug);
    return disclosuresByOrg[organizationSlug] ??
        const <PublicRiskDisclosure>[];
  }
}
