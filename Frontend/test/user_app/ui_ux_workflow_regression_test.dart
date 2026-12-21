import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/account/data/broker_repository.dart';
import 'package:wise_investor/apps/user/account/screens/account_workspace.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/apps/user/dashboard/data/mock_user_dashboard_repository.dart';
import 'package:wise_investor/apps/user/dashboard/models/user_dashboard_models.dart';
import 'package:wise_investor/apps/user/dashboard/utils/inr_formatter.dart';
import 'package:wise_investor/apps/user/dashboard/widgets/market_watchlist_section.dart';
import 'package:wise_investor/apps/user/markets/data/market_repository.dart';
import 'package:wise_investor/apps/user/recommendations/data/recommendation_repository.dart';
import 'package:wise_investor/apps/user/recommendations/data/suggestion_decision_repository.dart';
import 'package:wise_investor/apps/user/recommendations/models/recommendation_models.dart';
import 'package:wise_investor/apps/user/recommendations/screens/recommendation_detail_screen.dart';
import 'package:wise_investor/apps/user/recommendations/screens/recommendations_screen.dart';
import 'package:wise_investor/apps/user/recommendations/screens/suggestions_workspace.dart';
import 'package:wise_investor/apps/user/recommendations/widgets/recommendations_preview_section.dart';
import 'package:wise_investor/apps/user/screens/auth/user_login_screen.dart';
import 'package:wise_investor/apps/user/screens/user_home_screen.dart';
import 'package:wise_investor/apps/user/shared/broker_boundary.dart';
import 'package:wise_investor/apps/user/trading/data/order_repository.dart';
import 'package:wise_investor/apps/user/trading/models/trading_models.dart';
import 'package:wise_investor/apps/user/trading/screens/orders_and_activity_workspace.dart';
import 'package:wise_investor/apps/user/watchlist/data/watchlist_repository.dart';
import 'package:wise_investor/apps/user/watchlist/screens/watchlist_workspace.dart';
import 'package:wise_investor/shared/components/components.dart';

import '../support/fake_auth_service.dart';

class _FailingExecuteOrderRepository extends MockOrderRepository {
  _FailingExecuteOrderRepository({super.clock});

  @override
  Future<SimulatedStrategyExecution> executeRecommendation({
    required int recommendationId,
    required String executionMode,
    String? brokerAccountId,
    String? brokerAccountLabel,
    String? brokerName,
    String? recommendationCode,
    int? recommendationVersion,
    String? strategyName,
    String? underlyingSymbol,
    String? expiryDate,
    int lots = 1,
    String? idempotencyKey,
    int? amoLegNumber,
    String? amoLimitPrice,
    Map<int, String>? limitPrices,
  }) async {
    throw StateError('Simulated order submission failure.');
  }
}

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
  List<WatchlistEntry> get entries =>
      List<WatchlistEntry>.unmodifiable(_entries);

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
  List<WiseRecommendation> forInstrument(String symbol) =>
      items.where((r) => r.underlyingSymbol == symbol).toList(growable: false);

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

        await tester.ensureVisible(find.byTooltip('Remove TCS from watchlist'));
        await tester.tap(find.byTooltip('Remove TCS from watchlist'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Remove').last);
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
      int id = 2873,
      String title = 'janstock2026',
      RecommendationStatus status = RecommendationStatus.published,
      DateTime? entryEnd,
      double? entryMin,
      double? entryMax,
      double? targetValue,
      double? stopLossValue,
      double? legTarget = 185,
      double? legStopLoss = 65,
      List<RecommendationLegModel>? legs,
    }) {
      return WiseRecommendation(
        id: id,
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
        targetValue: targetValue,
        stopLossValue: stopLossValue,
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
      'Recommendation cards show researcher display title and code without instrument symbol before opening View Details',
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
        expect(find.text('REC-2873241D'), findsOneWidget);
        expect(find.text('Untitled Recommendation'), findsOneWidget);
        expect(find.text('REC-9999999A'), findsOneWidget);
        expect(find.textContaining('ICICIBANK'), findsNothing);
        expect(find.textContaining('HDFCBANK'), findsNothing);
        expect(find.byType(SuggestionsWorkspace), findsOneWidget);

        // Dashboard preview section also omits underlyingSymbol before tapping
        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.dark,
            home: Scaffold(
              body: SingleChildScrollView(
                child: RecommendationsPreviewSection(
                  recommendations: <WiseRecommendation>[namedRec, untitledRec],
                  onSelectRecommendation: (_) {},
                  clock: () => DateTime(2026, 12, 1, 10, 0),
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('janstock2026'), findsOneWidget);
        expect(find.text('REC-2873241D'), findsOneWidget);
        expect(find.text('Untitled Recommendation'), findsOneWidget);
        expect(find.text('REC-9999999A'), findsOneWidget);
        expect(find.textContaining('ICICIBANK'), findsNothing);
        expect(find.textContaining('HDFCBANK'), findsNothing);
      },
    );

    testWidgets(
      'Detail removes Target/Stop-Loss from Strategy Parameters, expands legs to show Entry Range, Target Point & Stop-Loss Point without ₹, and handles missing values without fallback or zeros',
      (WidgetTester tester) async {
        final now = DateTime(2026, 12, 1, 10, 0);
        final activeRec = buildRec(
          title: 'janstock2026',
          entryEnd: DateTime(2026, 12, 5, 15, 30),
          targetValue: 999,
          stopLossValue: 888,
          legs: const <RecommendationLegModel>[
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
              entryPriceMin: null,
              entryPriceMax: null,
              targetPrice: 1520.5,
              stopLossPrice: 1380,
              legStatus: 'ACTIVE',
            ),
            RecommendationLegModel(
              legNumber: 2,
              tradingSymbol: 'ICICIBANKFUT',
              instrumentName: 'ICICI Bank Futures',
              exchangeCode: 'NFO',
              transactionType: 'SELL',
              productType: 'NRML',
              quantityType: 'LOTS',
              recommendedQuantity: 1,
              lotSize: 700,
              entryPriceMin: 1440,
              entryPriceMax: 1455,
              targetPrice: null,
              stopLossPrice: 0,
              legStatus: 'ACTIVE',
            ),
          ],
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

        // Separate Target/Stop-Loss row removed from Strategy Parameters
        expect(find.text('Entry, Target & Stop-Loss'), findsNothing);
        expect(find.text('See individual legs'), findsNothing);
        expect(find.text('999'), findsNothing);
        expect(find.text('888'), findsNothing);

        // Collapsed legs keep details tucked inside expansion panel
        expect(find.text('Leg #1: ICICIBANK'), findsOneWidget);
        expect(find.text('Target Point'), findsNothing);
        expect(find.text('Stop-Loss Point'), findsNothing);

        // ACTIVE leg badge uses green (AppStatusVariant.success) + check icon
        final activeBadge = tester.widget<AppStatusBadge>(
          find.widgetWithText(AppStatusBadge, 'ACTIVE').first,
        );
        expect(activeBadge.variant, AppStatusVariant.success);
        expect(activeBadge.icon, isNotNull);

        // Expand Leg #1
        final leg1Tile = find.byKey(const ValueKey('rec-leg-1'));
        await tester.ensureVisible(leg1Tile);
        await tester.tap(leg1Tile);
        await tester.pumpAndSettle();

        expect(find.text('Entry Range'), findsOneWidget);
        expect(find.text('Target Point'), findsOneWidget);
        expect(find.text('Stop-Loss Point'), findsOneWidget);
        expect(find.text('Not specified'), findsOneWidget);
        expect(find.text('1520.5'), findsOneWidget);
        expect(find.text('1380'), findsOneWidget);
        expect(find.textContaining('₹1520'), findsNothing);
        expect(find.textContaining('₹1,520'), findsNothing);
        expect(find.textContaining('₹1380'), findsNothing);
        expect(find.textContaining('₹1,380'), findsNothing);
        expect(InrFormatter.formatPoints(1520.5), '1520.5');

        // Expand Leg #2 (missing / 0 target & stop-loss must NOT fall back to 999 / 888 or show 0)
        final leg2Tile = find.byKey(const ValueKey('rec-leg-2'));
        await tester.ensureVisible(leg2Tile);
        await tester.tap(leg2Tile);
        await tester.pumpAndSettle();

        expect(find.text('999'), findsNothing);
        expect(find.text('888'), findsNothing);
        expect(find.text('1440 – 1455'), findsOneWidget);
        expect(find.textContaining('₹1,440'), findsNothing);
        expect(find.text('Not specified'), findsNWidgets(3));
      },
    );

    testWidgets(
      'Recommendation Detail enforces Place All safety gates, handles errors cleanly, and Close dismisses without executing or declining',
      (WidgetTester tester) async {
        final now = DateTime(2026, 12, 1, 10, 0);
        final activeRec = buildRec(
          id: 101,
          title: 'Place All Workflow Idea',
          entryEnd: DateTime(2026, 12, 5, 15, 30),
        );

        // 1. Disabled Place All when zero broker accounts are connected
        final emptyBrokerRepo = MockBrokerRepository(clock: () => now);
        final decisionRepo = LocalSuggestionDecisionRepository(
          persistToStorage: false,
          clock: () => now,
        );
        final orderRepo = MockOrderRepository(clock: () => now);
        addTearDown(emptyBrokerRepo.dispose);
        addTearDown(decisionRepo.dispose);
        addTearDown(orderRepo.dispose);

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.dark,
            home: RecommendationDetailScreen(
              recommendation: activeRec,
              decisionRepository: decisionRepo,
              brokerRepository: emptyBrokerRepo,
              orderRepository: orderRepo,
              clock: () => now,
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('YES, ACCEPT'), findsNothing);
        expect(find.text('NO, DECLINE'), findsNothing);
        expect(find.text('Review Final Confirmation'), findsNothing);
        final disabledPlaceAll = tester.widget<AppButton>(
          find.widgetWithText(AppButton, 'Place All'),
        );
        expect(disabledPlaceAll.enabled, isFalse);

        // 2. Failing repository shows error banner and keeps screen intact
        final connectedBrokerRepo = MockBrokerRepository(
          initialAccounts: <ConnectedBrokerAccount>[
            ConnectedBrokerAccount(
              id: 'BRK-1',
              brokerCode: 'ZERODHA',
              brokerName: 'Zerodha',
              brokerClientId: 'ZD-101',
              accountAlias: 'Primary',
              status: BrokerAccountStatus.connected,
              lastAuthenticatedAt: now,
              lastSyncAt: now,
              isSimulated: true,
            ),
          ],
          clock: () => now,
        );
        final failingOrderRepo = _FailingExecuteOrderRepository(
          clock: () => now,
        );
        addTearDown(connectedBrokerRepo.dispose);
        addTearDown(failingOrderRepo.dispose);

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.dark,
            home: RecommendationDetailScreen(
              recommendation: activeRec,
              decisionRepository: decisionRepo,
              brokerRepository: connectedBrokerRepo,
              orderRepository: failingOrderRepo,
              clock: () => now,
            ),
          ),
        );
        await tester.pumpAndSettle();

        await tester.ensureVisible(find.text('Place All'));
        await tester.tap(find.text('Place All'));
        await tester.pumpAndSettle();
        expect(find.text('Place All Eligible Orders'), findsOneWidget);
        await tester.tap(find.text('Confirm & Place All'));
        await tester.pumpAndSettle();

        expect(find.text('Order Placement Error'), findsOneWidget);
        expect(
          find.textContaining('Simulated order submission failure.'),
          findsOneWidget,
        );

        // 3. Close dismisses route without placing orders or setting Declined status
        final beforeExecCount = orderRepo.strategyExecutions.length;
        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.dark,
            home: Builder(
              builder: (context) => Scaffold(
                body: Center(
                  child: ElevatedButton(
                    onPressed: () {
                      Navigator.of(context).push(
                        MaterialPageRoute<void>(
                          builder: (_) => RecommendationDetailScreen(
                            recommendation: activeRec,
                            decisionRepository: decisionRepo,
                            brokerRepository: connectedBrokerRepo,
                            orderRepository: orderRepo,
                            clock: () => now,
                          ),
                        ),
                      );
                    },
                    child: const Text('Open Rec'),
                  ),
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();
        await tester.tap(find.text('Open Rec'));
        await tester.pumpAndSettle();
        expect(find.byType(RecommendationDetailScreen), findsOneWidget);

        await tester.ensureVisible(find.text('Close'));
        await tester.tap(find.text('Close'));
        await tester.pumpAndSettle();

        expect(find.byType(RecommendationDetailScreen), findsNothing);
        expect(find.text('Open Rec'), findsOneWidget);
        expect(orderRepo.strategyExecutions.length, beforeExecCount);
        expect(decisionRepo.decisionFor(activeRec.id), isNull);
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

  group('9. My Trades Responsive & Overflow Regression', () {
    testWidgets(
      'OrdersAndActivityWorkspace renders collapsed and expanded executions without overflow at 320, 360, 390, 800, and 1280 widths',
      (WidgetTester tester) async {
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        tester.view.devicePixelRatio = 1.0;

        final now = DateTime(2026, 12, 8, 11, 30);
        final orderRepo = MockOrderRepository(clock: () => now);
        addTearDown(orderRepo.dispose);

        // Ensure an active execution with a long symbol, long title, long ID,
        // PARTIALLY EXECUTED status, and cancellable PARTIALLY FILLED leg exists.
        orderRepo.submitStrategyOrder(
          MultiLegStrategyDraft(
            strategyName: 'Very Long Multi-Leg Bear Call Spread Strategy Execution Title For Overflow Verification',
            description:
                'Execution mode: Assisted • Broker: Zerodha (ZD-DEMO-999)',
            underlyingSymbol: 'NIFTY26DEC24500CEWEEKLYOVERFLOWCHECK',
            expiryDate: '2026-12-31',
            legs: const <StrategyLegDraft>[
              StrategyLegDraft(
                legNumber: 1,
                underlyingSymbol: 'NIFTY',
                tradingSymbol: 'NIFTY26DEC24500CEWEEKLYLONGLEG1',
                instrumentName: 'NIFTY 24500 CE Weekly',
                exchangeCode: 'NFO',
                side: TradeSide.buy,
                isOption: true,
                optionType: OptionType.ce,
                strikePrice: 24500,
                expiryDate: '2026-12-31',
                lotSize: 75,
                lots: 2,
                orderType: OrderType.limit,
                productType: ProductType.nrml,
                simulatedLtp: 215.5,
                limitPrice: 215.5,
              ),
              StrategyLegDraft(
                legNumber: 2,
                underlyingSymbol: 'NIFTY',
                tradingSymbol: 'NIFTY26DEC24800CEWEEKLYLONGLEG2',
                instrumentName: 'NIFTY 24800 CE Weekly',
                exchangeCode: 'NFO',
                side: TradeSide.sell,
                isOption: true,
                optionType: OptionType.ce,
                strikePrice: 24800,
                expiryDate: '2026-12-31',
                lotSize: 75,
                lots: 2,
                orderType: OrderType.limit,
                productType: ProductType.nrml,
                simulatedLtp: 95.0,
                limitPrice: 95.0,
              ),
            ],
          ),
          simulation: OrderSimulationOutcome.partiallyFilled,
        );

        for (final width in <double>[320, 360, 390, 800, 1280]) {
          tester.view.physicalSize = Size(width, 900);
          await tester.pumpWidget(
            MaterialApp(
              theme: UserTheme.dark,
              home: Scaffold(
                body: SingleChildScrollView(
                  padding: const EdgeInsets.all(16),
                  child: OrdersAndActivityWorkspace(
                    orderRepository: orderRepo,
                    clock: () => now,
                  ),
                ),
              ),
            ),
          );
          await tester.pumpAndSettle();
          expect(
            tester.takeException(),
            isNull,
            reason: 'Collapsed My Trades overflowed at width $width',
          );

          // Expand the first execution tile (which includes Cancel Leg button)
          final tileFinder = find.byType(ExpansionTile).first;
          await tester.ensureVisible(tileFinder);
          await tester.tap(tileFinder);
          await tester.pumpAndSettle();
          expect(
            tester.takeException(),
            isNull,
            reason: 'Expanded My Trades overflowed at width $width',
          );
          expect(find.text('Cancel Leg'), findsWidgets);
        }
      },
    );

    testWidgets(
      'Mobile demo banner collapses to 1 line with Details dialog while skeleton placeholders render without overflow',
      (WidgetTester tester) async {
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        tester.view.devicePixelRatio = 1.0;
        tester.view.physicalSize = const Size(390, 844);

        final now = DateTime(2026, 12, 1, 10, 0);
        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.dark,
            home: UserHomeScreen(
              environmentLabel: 'development',
              authService: FakeAuthService(
                initialSession: FakeAuthService.authenticatedSession(),
              ),
              repository: const MockUserDashboardRepository(),
              clock: () => now,
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.textContaining('not live market data'), findsOneWidget);
        expect(find.text('Details'), findsOneWidget);

        await tester.tap(find.text('Details'));
        await tester.pumpAndSettle();
        expect(find.text('Demo Market Data'), findsOneWidget);
        expect(find.text('Close'), findsOneWidget);

        await tester.tap(find.text('Close'));
        await tester.pumpAndSettle();
        expect(find.text('Demo Market Data'), findsNothing);

        // Verify skeleton components render cleanly without overflow on narrow screens
        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.dark,
            home: const Scaffold(
              body: SingleChildScrollView(
                child: Column(
                  children: [
                    AppDashboardSkeleton(),
                    SizedBox(height: 16),
                    AppTableSkeleton(rows: 3, message: 'Loading watchlist...'),
                  ],
                ),
              ),
            ),
          ),
        );
        await tester.pump();
        expect(tester.takeException(), isNull);
        expect(find.text('Loading investment dashboard...'), findsOneWidget);
        expect(find.text('Loading watchlist...'), findsOneWidget);
      },
    );
  });
}
