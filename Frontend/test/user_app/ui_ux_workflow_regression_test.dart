import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/account/screens/account_workspace.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/apps/user/dashboard/data/mock_user_dashboard_repository.dart';
import 'package:wise_investor/apps/user/dashboard/models/user_dashboard_models.dart';
import 'package:wise_investor/apps/user/dashboard/utils/inr_formatter.dart';
import 'package:wise_investor/apps/user/dashboard/widgets/market_watchlist_section.dart';
import 'package:wise_investor/apps/user/markets/data/market_repository.dart';
import 'package:wise_investor/apps/user/recommendations/data/recommendation_repository.dart';
import 'package:wise_investor/apps/user/recommendations/models/recommendation_models.dart';
import 'package:wise_investor/apps/user/recommendations/screens/recommendation_detail_screen.dart';
import 'package:wise_investor/apps/user/recommendations/screens/recommendations_screen.dart';
import 'package:wise_investor/apps/user/recommendations/screens/suggestions_workspace.dart';
import 'package:wise_investor/apps/user/screens/auth/user_login_screen.dart';
import 'package:wise_investor/apps/user/screens/user_home_screen.dart';
import 'package:wise_investor/apps/user/watchlist/data/watchlist_repository.dart';
import 'package:wise_investor/apps/user/watchlist/screens/watchlist_workspace.dart';
import 'package:wise_investor/shared/components/components.dart';

import '../support/fake_auth_service.dart';

class _ControllableWatchlistRepository extends WatchlistRepository {
  _ControllableWatchlistRepository({
    List<WatchlistEntry> initialEntries = const <WatchlistEntry>[],
    bool isLoading = false,
    String? errorMessage,
  }) : _entries = List<WatchlistEntry>.of(initialEntries),
       _loading = isLoading,
       _error = errorMessage;

  final List<WatchlistEntry> _entries;
  bool _loading;
  String? _error;
  int loadCalls = 0;

  @override
  List<WatchlistEntry> get entries => List<WatchlistEntry>.unmodifiable(_entries);

  @override
  Set<String> get trackedSymbols =>
      _entries.map((e) => e.tradingSymbol.toUpperCase()).toSet();

  @override
  bool get isLoading => _loading;

  @override
  String? get errorMessage => _error;

  @override
  bool isWatched(String tradingSymbol) {
    final normalized = tradingSymbol.trim().toUpperCase();
    return _entries.any((e) => e.tradingSymbol.toUpperCase() == normalized);
  }

  void setLoading(bool loading) {
    _loading = loading;
    notifyListeners();
  }

  void setError(String? message) {
    _error = message;
    notifyListeners();
  }

  @override
  Future<void> load() async {
    loadCalls++;
  }

  @override
  Future<void> addInstrument(String tradingSymbol, {String? notes}) async {
    final normalized = tradingSymbol.trim().toUpperCase();
    if (!isWatched(normalized)) {
      _entries.insert(
        0,
        WatchlistEntry(
          tradingSymbol: normalized,
          addedAt: DateTime(2026, 12, 1, 10, 0),
          notes: notes,
        ),
      );
      notifyListeners();
    }
  }

  @override
  Future<void> removeInstrument(String tradingSymbol) async {
    final normalized = tradingSymbol.trim().toUpperCase();
    _entries.removeWhere((e) => e.tradingSymbol.toUpperCase() == normalized);
    notifyListeners();
  }

  @override
  Future<bool> toggleInstrument(String tradingSymbol) async {
    if (isWatched(tradingSymbol)) {
      await removeInstrument(tradingSymbol);
      return false;
    }
    await addInstrument(tradingSymbol);
    return true;
  }

  @override
  void clearError() {
    _error = null;
    notifyListeners();
  }
}

class _FixedRecommendationRepository implements RecommendationRepository {
  const _FixedRecommendationRepository(this.items);

  final List<WiseRecommendation> items;

  @override
  Future<WiseRecommendation?> fetchById(int id) async => getById(id);

  @override
  Future<List<WiseRecommendation>> fetchRecommendations() async => items;

  @override
  List<WiseRecommendation> forInstrument(String symbol) => items
      .where((r) => r.underlyingSymbol == symbol)
      .toList(growable: false);

  @override
  List<WiseRecommendation> forStrategies() => items;

  @override
  WiseRecommendation? getById(int id) {
    for (final item in items) {
      if (item.id == id) return item;
    }
    return null;
  }

  @override
  List<WiseRecommendation> getInitialRecommendations() => items;
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('1. Login Screen Typography & Environment Footer', () {
    testWidgets(
      'displays Email Address label and hides Environment: Development in development and production',
      (WidgetTester tester) async {
        for (final env in const <String>['development', 'production']) {
          await tester.pumpWidget(
            MaterialApp(
              theme: UserTheme.dark,
              home: UserLoginScreen(
                authService: FakeAuthService(),
                environmentLabel: env,
              ),
            ),
          );
          await tester.pumpAndSettle();

          expect(find.text('Email Address'), findsOneWidget);
          expect(find.text('Email address'), findsNothing);
          expect(find.textContaining('Eamil'), findsNothing);
          expect(find.textContaining('Environment:'), findsNothing);
          expect(find.textContaining('development'), findsNothing);
        }
      },
    );
  });

  group('2. Dashboard & Watchlist Synchronization', () {
    testWidgets(
      'Desktop Dashboard Watchlist mirrors WatchlistRepository add/remove and unquoted items consistently',
      (WidgetTester tester) async {
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        tester.view.devicePixelRatio = 1.0;
        tester.view.physicalSize = const Size(1280, 900);

        final watchlistRepo = _ControllableWatchlistRepository(
          initialEntries: <WatchlistEntry>[
            WatchlistEntry(
              tradingSymbol: 'RELIANCE',
              addedAt: DateTime(2026, 12, 1, 9, 30),
            ),
            WatchlistEntry(
              tradingSymbol: 'UNQUOTEDX',
              addedAt: DateTime(2026, 12, 1, 9, 35),
            ),
          ],
        );
        addTearDown(watchlistRepo.dispose);

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.dark,
            home: UserHomeScreen(
              environmentLabel: 'production',
              authService: FakeAuthService(
                initialSession: FakeAuthService.authenticatedSession(),
              ),
              repository: const EmptyUserDashboardRepository(),
              marketRepository: const MockMarketRepository(),
              watchlistRepository: watchlistRepo,
              clock: () => DateTime(2026, 12, 1, 10, 0),
            ),
          ),
        );
        await tester.pumpAndSettle();

        final watchlistSection = find.byType(MarketWatchlistSection);
        expect(
          find.descendant(
            of: watchlistSection,
            matching: find.text('Reliance Industries Ltd.'),
          ),
          findsOneWidget,
        );
        expect(
          find.descendant(
            of: watchlistSection,
            matching: find.text('UNQUOTEDX'),
          ),
          findsWidgets,
        );
        expect(
          find.descendant(
            of: watchlistSection,
            matching: find.text('Quote unavailable'),
          ),
          findsOneWidget,
        );

        // Add TCS via shared repository -> reflected immediately on Dashboard Watchlist
        await watchlistRepo.addInstrument('TCS');
        await tester.pumpAndSettle();
        expect(
          find.descendant(
            of: watchlistSection,
            matching: find.text('Tata Consultancy Services Ltd.'),
          ),
          findsOneWidget,
        );

        // Navigate to Watchlist workspace -> remove TCS -> Dashboard updates too
        await tester.tap(
          find.descendant(
            of: find.byType(AppSidebarNav),
            matching: find.text('Watchlist'),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('My Watchlist (3)'), findsOneWidget);
        expect(find.text('Tata Consultancy Services Ltd.'), findsOneWidget);

        await tester.ensureVisible(
          find.byTooltip('Remove TCS from watchlist'),
        );
        await tester.tap(find.byTooltip('Remove TCS from watchlist'));
        await tester.pumpAndSettle();
        expect(find.text('My Watchlist (2)'), findsOneWidget);

        await tester.tap(
          find.descendant(
            of: find.byType(AppSidebarNav),
            matching: find.text('Dashboard'),
          ),
        );
        await tester.pumpAndSettle();
        expect(
          find.descendant(
            of: watchlistSection,
            matching: find.text('Tata Consultancy Services Ltd.'),
          ),
          findsNothing,
        );
      },
    );

    testWidgets(
      'Dashboard Watchlist and WatchlistWorkspace handle loading and error retry states cleanly',
      (WidgetTester tester) async {
        final repo = _ControllableWatchlistRepository(isLoading: true);
        addTearDown(repo.dispose);

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.dark,
            home: Scaffold(
              body: SingleChildScrollView(
                child: Column(
                  children: [
                    ListenableBuilder(
                      listenable: repo,
                      builder: (context, _) => MarketWatchlistSection(
                        marketIndices: const <MarketIndexItem>[],
                        watchlist: repo.entries
                            .map(
                              (e) => WatchlistItem(
                                symbol: e.tradingSymbol,
                                name: e.tradingSymbol,
                                exchange: 'NSE',
                                sector: 'Watchlist',
                                price: 0,
                                dayChangeAmount: 0,
                                dayChangePercent: 0,
                                hasQuote: false,
                              ),
                            )
                            .toList(growable: false),
                        isWatchlistLoading: repo.isLoading,
                        watchlistErrorMessage: repo.errorMessage,
                        onRetryWatchlist: repo.load,
                      ),
                    ),
                    WatchlistWorkspace(
                      watchlistRepository: repo,
                      marketRepository: const EmptyMarketRepository(),
                      onOpenInstrument: (_) {},
                      onOpenMarkets: () {},
                    ),
                  ],
                ),
              ),
            ),
          ),
        );
        await tester.pump();

        expect(find.text('Loading watchlist...'), findsWidgets);

        repo.setLoading(false);
        repo.setError('Simulated watchlist error');
        await tester.pumpAndSettle();

        expect(find.text('Watchlist Sync Error'), findsOneWidget);
        expect(find.text('Unable to Load Watchlist'), findsOneWidget);
        expect(find.text('Retry'), findsNWidgets(2));

        await tester.tap(find.text('Retry').first);
        await tester.pumpAndSettle();
        expect(repo.loadCalls, greaterThanOrEqualTo(1));
      },
    );
  });

  group('4 & 5. Primary Navigation Order & Top-Right Account Menu', () {
    const expectedOrder = <String>[
      'Dashboard',
      'Recommendations',
      'My Trades',
      'Market',
      'Watchlist',
      'Subscription',
      'Help & Support',
    ];

    testWidgets(
      'enforces exact 7-item nav order across Desktop, Tablet, and Mobile Drawer without Account item',
      (WidgetTester tester) async {
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        tester.view.devicePixelRatio = 1.0;

        Widget buildShell() => MaterialApp(
          theme: UserTheme.dark,
          home: UserHomeScreen(
            environmentLabel: 'production',
            authService: FakeAuthService(
              initialSession: FakeAuthService.authenticatedSession(),
            ),
            repository: const MockUserDashboardRepository(),
            clock: () => DateTime(2026, 12, 1, 10, 0),
          ),
        );

        // Desktop sidebar exact top-to-bottom order
        tester.view.physicalSize = const Size(1280, 900);
        await tester.pumpWidget(buildShell());
        await tester.pumpAndSettle();

        expect(
          find.descendant(
            of: find.byType(AppSidebarNav),
            matching: find.text('Account'),
          ),
          findsNothing,
        );
        var previousTop = -1.0;
        for (final label in expectedOrder) {
          final item = find.descendant(
            of: find.byType(AppSidebarNav),
            matching: find.text(label),
          );
          expect(item, findsOneWidget);
          final top = tester.getRect(item).top;
          expect(top, greaterThan(previousTop));
          previousTop = top;
        }

        // Tablet rail exact top-to-bottom order
        tester.view.physicalSize = const Size(800, 900);
        await tester.pumpWidget(buildShell());
        await tester.pumpAndSettle();

        expect(
          find.descendant(
            of: find.byType(AppNavigationRailNav),
            matching: find.text('Account'),
          ),
          findsNothing,
        );
        previousTop = -1.0;
        for (final label in expectedOrder) {
          final item = find.descendant(
            of: find.byType(AppNavigationRailNav),
            matching: find.text(label),
          );
          expect(item, findsOneWidget);
          final top = tester.getRect(item).top;
          expect(top, greaterThan(previousTop));
          previousTop = top;
        }

        // Mobile drawer exact top-to-bottom order
        tester.view.physicalSize = const Size(390, 844);
        await tester.pumpWidget(buildShell());
        await tester.pumpAndSettle();
        await tester.tap(find.byTooltip('Open navigation menu'));
        await tester.pumpAndSettle();

        expect(
          find.descendant(
            of: find.byType(Drawer),
            matching: find.text('Account'),
          ),
          findsNothing,
        );
        previousTop = -1.0;
        for (final label in expectedOrder) {
          final item = find.descendant(
            of: find.byType(Drawer),
            matching: find.text(label),
          );
          expect(item, findsOneWidget);
          final top = tester.getRect(item).top;
          expect(top, greaterThan(previousTop));
          previousTop = top;
        }
      },
    );

    testWidgets(
      'top-right Account menu dismisses on outside tap, opens Account Settings, and signs out via AuthService',
      (WidgetTester tester) async {
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        tester.view.devicePixelRatio = 1.0;
        tester.view.physicalSize = const Size(1280, 900);

        final auth = FakeAuthService(
          initialSession: FakeAuthService.authenticatedSession(),
        );

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.dark,
            home: UserHomeScreen(
              environmentLabel: 'production',
              authService: auth,
              repository: const MockUserDashboardRepository(),
              clock: () => DateTime(2026, 12, 1, 10, 0),
            ),
          ),
        );
        await tester.pumpAndSettle();

        // Standalone Sign out text button is gone from header
        expect(find.text('Sign out'), findsNothing);

        // Open Account menu -> outside tap dismisses it cleanly
        await tester.tap(find.byTooltip('Account menu'));
        await tester.pumpAndSettle();
        expect(find.text('Account Settings'), findsOneWidget);
        expect(find.text('Sign Out'), findsOneWidget);

        await tester.tapAt(const Offset(400, 400));
        await tester.pumpAndSettle();
        expect(find.text('Account Settings'), findsNothing);
        expect(find.byType(AccountWorkspace), findsNothing);

        // Open Account menu -> select Account Settings -> navigates to AccountWorkspace
        await tester.tap(find.byTooltip('Account menu'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Account Settings'));
        await tester.pumpAndSettle();
        expect(find.byType(AccountWorkspace), findsOneWidget);
        expect(find.text('Account & Settings'), findsOneWidget);

        // Open Account menu -> select Sign Out -> calls authService.logout()
        await tester.tap(find.byTooltip('Account menu'));
        await tester.pumpAndSettle();
        await tester.tap(
          find.descendant(
            of: find.byType(PopupMenuItem<String>),
            matching: find.text('Sign Out'),
          ),
        );
        await tester.pumpAndSettle();
        expect(auth.didCall('logout'), isTrue);
      },
    );
  });

  group('6, 7 & 8. Recommendation List, Detail, Leg Statuses & Point Levels', () {
    WiseRecommendation buildRec({
      String title = 'janstock2026',
      RecommendationStatus status = RecommendationStatus.published,
      DateTime? entryEnd,
      double? entryMin,
      double? entryMax,
      double? legTarget = 185,
      double? legStopLoss = 65,
      List<RecommendationLegModel>? legs,
    }) {
      return WiseRecommendation(
        id: 2873,
        recommendationCode: 'REC-2873241D',
        title: title,
        description: 'Momentum bank idea.',
        rationale: 'Clean breakout structure.',
        strategyType: RecommendationStrategyType.bullish,
        category: RecommendationCategory.equity,
        underlyingSymbol: 'ICICIBANK',
        exchangeCode: 'NSE',
        riskLevel: RecommendationRiskLevel.medium,
        validity: RecommendationValidity.swing,
        status: status,
        publishedAt: DateTime(2026, 12, 1, 9, 30),
        entryEnd: entryEnd,
        version: 3,
        legs:
            legs ??
            <RecommendationLegModel>[
              RecommendationLegModel(
                legNumber: 1,
                tradingSymbol: 'ICICIBANK',
                instrumentName: 'ICICI Bank Ltd.',
                exchangeCode: 'NSE',
                transactionType: 'BUY',
                productType: 'CNC',
                quantityType: 'SHARES',
                recommendedQuantity: 10,
                lotSize: 1,
                entryPriceMin: entryMin,
                entryPriceMax: entryMax,
                targetPrice: legTarget,
                stopLossPrice: legStopLoss,
                legStatus: 'ACTIVE',
              ),
            ],
      );
    }

    testWidgets(
      'Recommendation list displays researcher name primarily and handles blank title gracefully',
      (WidgetTester tester) async {
        final namedRec = buildRec(title: 'janstock2026');
        final untitledRec = WiseRecommendation(
          id: 2874,
          recommendationCode: 'REC-9999999A',
          title: '   ',
          description: 'No title test',
          rationale: '',
          strategyType: RecommendationStrategyType.neutral,
          category: RecommendationCategory.equity,
          underlyingSymbol: 'HDFCBANK',
          exchangeCode: 'NSE',
          riskLevel: RecommendationRiskLevel.low,
          validity: RecommendationValidity.intraday,
          status: RecommendationStatus.active,
          publishedAt: DateTime(2026, 12, 1, 9, 30),
          legs: const <RecommendationLegModel>[],
          version: 1,
        );

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.dark,
            home: RecommendationsScreen(
              recommendationRepository: _FixedRecommendationRepository(
                <WiseRecommendation>[namedRec, untitledRec],
              ),
              clock: () => DateTime(2026, 12, 1, 10, 0),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('Recommendations'), findsOneWidget);
        expect(find.text('Recommendations (2)'), findsOneWidget);
        expect(find.text('Suggestions'), findsNothing);

        expect(find.text('janstock2026'), findsOneWidget);
        expect(find.text('ICICIBANK • REC-2873241D'), findsOneWidget);
        expect(find.text('Untitled Recommendation'), findsOneWidget);
        expect(find.text('HDFCBANK • REC-9999999A'), findsOneWidget);
        expect(
          find.byType(SuggestionsWorkspace),
          findsOneWidget,
        );
      },
    );

    testWidgets(
      'Detail header shows rec name (not REC-code • v3), removes rec-level Entry/Target/SL, uses green ACTIVE badge, and shows leg Target/Stop-Loss Points without ₹ even when entry range is null',
      (WidgetTester tester) async {
        final now = DateTime(2026, 12, 1, 10, 0);
        final activeRec = buildRec(
          title: 'janstock2026',
          entryEnd: DateTime(2026, 12, 5, 15, 30),
          entryMin: null,
          entryMax: null,
          legTarget: 1520.5,
          legStopLoss: 1380,
        );

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.dark,
            home: RecommendationDetailScreen(
              recommendation: activeRec,
              clock: () => now,
            ),
          ),
        );
        await tester.pumpAndSettle();

        // AppBar displays recommendation name, NOT technical code/version
        expect(
          find.descendant(
            of: find.byType(AppBar),
            matching: find.text('janstock2026'),
          ),
          findsOneWidget,
        );
        expect(find.textContaining('REC-2873241D • v3'), findsNothing);

        // Summary defers Entry, Target & Stop-Loss to individual legs
        expect(find.text('Entry, Target & Stop-Loss'), findsOneWidget);
        expect(find.text('See individual legs'), findsOneWidget);
        expect(find.text('Entry Range'), findsNothing);

        // Per-leg Target Point & Stop-Loss Point render without ₹ even when entry range is null
        expect(
          find.text('Target Point: 1520.5 • Stop-Loss Point: 1380'),
          findsOneWidget,
        );
        expect(find.textContaining('₹1520'), findsNothing);
        expect(find.textContaining('₹1,520'), findsNothing);
        expect(find.textContaining('₹1380'), findsNothing);
        expect(find.textContaining('₹1,380'), findsNothing);
        expect(
          InrFormatter.formatPoints(1520.5),
          '1520.5',
        );

        // ACTIVE leg badge uses green (AppStatusVariant.success) + check icon
        final activeBadge = tester.widget<AppStatusBadge>(
          find.widgetWithText(AppStatusBadge, 'ACTIVE'),
        );
        expect(activeBadge.variant, AppStatusVariant.success);
        expect(activeBadge.icon, isNotNull);
      },
    );

    testWidgets(
      'Expired recommendation never presents ACTIVE legs while preserving CLOSED and CANCELLED terminal leg states',
      (WidgetTester tester) async {
        final now = DateTime(2026, 12, 10, 10, 0);
        final expiredRec = buildRec(
          title: 'Expired Options Idea',
          status: RecommendationStatus.active,
          entryEnd: DateTime(2026, 12, 5, 15, 30),
          legs: const <RecommendationLegModel>[
            RecommendationLegModel(
              legNumber: 1,
              tradingSymbol: 'NIFTY26DEC24500CE',
              instrumentName: 'NIFTY 24500 CE',
              exchangeCode: 'NFO',
              transactionType: 'BUY',
              productType: 'NRML',
              quantityType: 'LOTS',
              recommendedQuantity: 1,
              lotSize: 75,
              legStatus: 'ACTIVE',
            ),
            RecommendationLegModel(
              legNumber: 2,
              tradingSymbol: 'NIFTY26DEC24800CE',
              instrumentName: 'NIFTY 24800 CE',
              exchangeCode: 'NFO',
              transactionType: 'SELL',
              productType: 'NRML',
              quantityType: 'LOTS',
              recommendedQuantity: 1,
              lotSize: 75,
              legStatus: 'CLOSED',
            ),
            RecommendationLegModel(
              legNumber: 3,
              tradingSymbol: 'NIFTY26DEC24200PE',
              instrumentName: 'NIFTY 24200 PE',
              exchangeCode: 'NFO',
              transactionType: 'BUY',
              productType: 'NRML',
              quantityType: 'LOTS',
              recommendedQuantity: 1,
              lotSize: 75,
              legStatus: 'CANCELLED',
            ),
          ],
        );

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.dark,
            home: RecommendationDetailScreen(
              recommendation: expiredRec,
              clock: () => now,
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('Recommendation Expired'), findsOneWidget);
        expect(find.text('ACTIVE'), findsNothing);
        expect(find.text('EXPIRED'), findsOneWidget);
        expect(find.text('CLOSED'), findsOneWidget);
        expect(find.text('CANCELLED'), findsOneWidget);
      },
    );
  });
}
