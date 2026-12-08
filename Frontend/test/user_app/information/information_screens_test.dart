import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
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
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/models/paginated_response.dart';
import 'package:wise_investor/core/network/api_exception.dart';

import '../../support/fake_auth_service.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  testWidgets('information route is guest accessible from the login screen', (
    tester,
  ) async {
    final authService = FakeAuthService();
    final router = UserRouter(
      config: AppConfig.fromEnvironment(flavor: AppFlavor.user),
      authService: authService,
      informationRepository: _FakeInformationRepository(),
    );
    await tester.pumpWidget(_routerApp(router, UserRoutes.login));
    await tester.pumpAndSettle();

    expect(find.text('Sign in to your account'), findsOneWidget);
    final informationLink = find.text('Browse public information');
    await tester.ensureVisible(informationLink);
    await tester.tap(informationLink);
    await tester.pumpAndSettle();

    expect(find.text('Information Hub'), findsWidgets);
    expect(find.text('No published information pages'), findsOneWidget);
  });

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
        home: InformationHubScreen(repository: repository),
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
        home: InformationHubScreen(repository: failingRepository),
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
        ),
      ),
    );
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.text('Content not published'), findsOneWidget);

    await tester.pumpWidget(
      MaterialApp(
        theme: UserTheme.light,
        home: InformationFaqScreen(repository: _FakeInformationRepository()),
      ),
    );
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.text('No published FAQs'), findsOneWidget);
  });

  testWidgets('Help & Support links to the public information hub', (
    tester,
  ) async {
    final router = UserRouter(
      config: AppConfig.fromEnvironment(flavor: AppFlavor.user),
      authService: FakeAuthService(),
      informationRepository: _FakeInformationRepository(),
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

    expect(find.text('No published information pages'), findsOneWidget);
  });

  testWidgets('announcement card opens its native detail screen', (
    tester,
  ) async {
    final repository = _FakeInformationRepository()
      ..announcements = <PublicAnnouncement>[
        PublicAnnouncement(
          id: 8,
          title: 'Published announcement',
          summary: 'Approved summary',
          contentBlocks: <InformationContentBlock>[
            InformationContentBlock(
              type: InformationContentBlockType.paragraph,
              text: 'Approved announcement details.',
            ),
          ],
          publishedAt: DateTime.utc(2026, 12, 1),
        ),
      ];
    final router = UserRouter(
      config: AppConfig.fromEnvironment(flavor: AppFlavor.user),
      authService: FakeAuthService(),
      informationRepository: repository,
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
          home: InformationHubScreen(repository: repository),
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
        home: InformationHubScreen(repository: repository),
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
  List<PublicAnnouncement> announcements = const <PublicAnnouncement>[];

  @override
  Future<PaginatedResponse<InformationPage>> fetchPages({
    int page = 1,
    int pageSize = 20,
  }) {
    pageListCalls++;
    if (pagesCompleter != null) return pagesCompleter!.future;
    if (pagesError != null && pageListCalls == 1) {
      return Future<PaginatedResponse<InformationPage>>.error(pagesError!);
    }
    return Future<PaginatedResponse<InformationPage>>.value(_pageResponse());
  }

  @override
  Future<InformationPage> fetchPage(String slug) {
    if (pageError != null) {
      return Future<InformationPage>.error(pageError!);
    }
    return Future<InformationPage>.value(
      const InformationPage(
        slug: 'about-us',
        title: 'About Us',
        summary: 'Approved summary',
        version: 1,
        contentBlocks: <InformationContentBlock>[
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
    int page = 1,
    int pageSize = 20,
    String? category,
  }) async => _response(const <InformationFAQ>[]);

  @override
  Future<PaginatedResponse<PublicAnnouncement>> fetchAnnouncements({
    int page = 1,
    int pageSize = 20,
  }) async => _response(announcements);

  @override
  Future<List<PublicRiskDisclosure>> fetchRiskDisclosures() async =>
      const <PublicRiskDisclosure>[];
}
