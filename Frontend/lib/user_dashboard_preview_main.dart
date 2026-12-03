import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'apps/user/account/data/broker_repository.dart';
import 'apps/user/app/user_theme.dart';
import 'apps/user/dashboard/data/mock_user_dashboard_repository.dart';
import 'apps/user/dashboard/widgets/dashboard_header.dart';
import 'apps/user/dashboard/widgets/user_dashboard_scaffold.dart';
import 'apps/user/markets/data/market_repository.dart';
import 'apps/user/notifications/data/notification_repository.dart';
import 'apps/user/portfolio/data/broker_portfolio_repository.dart';
import 'apps/user/recommendations/data/recommendation_repository.dart';
import 'apps/user/recommendations/data/suggestion_decision_repository.dart';
import 'apps/user/shared/broker_boundary.dart';
import 'apps/user/trading/data/order_repository.dart';
import 'apps/user/watchlist/data/watchlist_repository.dart';
import 'shared/components/components.dart';
import 'shared/themes/app_spacing.dart';
import 'shared/themes/theme_controller.dart';
import 'shared/themes/theme_scope.dart';
import 'shared/utilities/app_logger.dart';

/// Development-only entry point to preview the WiseInvestor User Dashboard
/// directly without a running Backend or authentication session.
///
/// Launch with:
/// `flutter run -d chrome -t lib/user_dashboard_preview_main.dart`
void main() {
  WidgetsFlutterBinding.ensureInitialized();
  AppLogger.info('Starting WiseInvestor User Dashboard Preview (Demo Only)');
  runApp(const UserDashboardPreviewApp());
}

/// Isolated development preview root widget that composes [UserDashboardScaffold]
/// with deterministic Mock repositories and [ThemeController] without
/// initializing authentication, secure storage, or network clients.
class UserDashboardPreviewApp extends StatefulWidget {
  const UserDashboardPreviewApp({
    super.key,
    this.themeController,
    this.preferencesLoader,
    this.repository,
    this.clock,
  });

  static const UserDisplayProfile demoProfile = UserDisplayProfile(
    displayName: 'Aarav Mehta (Demo)',
    email: 'demo.preview@wiseinvestor.local',
    initials: 'AM',
  );

  static const String previewIndicatorText = 'DEMO PREVIEW — NOT AUTHENTICATED';

  final ThemeController? themeController;
  final Future<SharedPreferences> Function()? preferencesLoader;
  final UserDashboardRepository? repository;
  final DateTime Function()? clock;

  @override
  State<UserDashboardPreviewApp> createState() =>
      _UserDashboardPreviewAppState();
}

class _UserDashboardPreviewAppState extends State<UserDashboardPreviewApp> {
  ThemeController? _themeController;
  bool _ownsController = false;
  bool _isLoadingTheme = true;
  int _asyncGeneration = 0;

  late final MockBrokerRepository _previewBrokerRepo;
  late final MockBrokerPortfolioRepository _previewPortfolioRepo;
  late final MockMarketRepository _previewMarketRepo;
  late final LocalWatchlistRepository _previewWatchlistRepo;
  late final MockOrderRepository _previewOrderRepo;
  late final MockRecommendationRepository _previewRecommendationRepo;
  late final LocalSuggestionDecisionRepository _previewDecisionRepo;
  late final MockNotificationRepository _previewNotificationRepo;

  @override
  void initState() {
    super.initState();
    _previewBrokerRepo = MockBrokerRepository(clock: widget.clock);
    _previewPortfolioRepo = MockBrokerPortfolioRepository(clock: widget.clock);
    _previewMarketRepo = const MockMarketRepository();
    _previewWatchlistRepo = LocalWatchlistRepository(
      initialSymbols: LocalWatchlistRepository.defaultDemoSymbols,
      enablePersistence: false,
      clock: widget.clock,
    );
    _previewOrderRepo = MockOrderRepository(clock: widget.clock);
    _previewRecommendationRepo = const MockRecommendationRepository();
    _previewDecisionRepo = LocalSuggestionDecisionRepository(
      persistToStorage: false,
      clock: widget.clock,
    );
    _previewNotificationRepo = MockNotificationRepository(clock: widget.clock);

    final injected = widget.themeController;
    if (injected != null) {
      _themeController = injected;
      _ownsController = false;
      _isLoadingTheme = false;
    } else {
      _ownsController = true;
      _isLoadingTheme = true;
      _initializeThemeController();
    }
  }

  @override
  void didUpdateWidget(covariant UserDashboardPreviewApp oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.themeController != oldWidget.themeController) {
      _asyncGeneration++;
      if (_ownsController) {
        _themeController?.dispose();
      }
      final injected = widget.themeController;
      if (injected != null) {
        setState(() {
          _themeController = injected;
          _ownsController = false;
          _isLoadingTheme = false;
        });
      } else {
        setState(() {
          _themeController = null;
          _ownsController = true;
          _isLoadingTheme = true;
        });
        _initializeThemeController();
      }
    }
  }

  Future<void> _initializeThemeController() async {
    final generation = _asyncGeneration;
    try {
      final controller = await ThemeController.create(
        preferencesLoader: widget.preferencesLoader,
      );
      if (!mounted || generation != _asyncGeneration) {
        controller.dispose();
        return;
      }
      setState(() {
        _themeController = controller;
        _isLoadingTheme = false;
      });
    } catch (_) {
      if (!mounted || generation != _asyncGeneration) {
        return;
      }
      setState(() {
        _themeController = ThemeController();
        _isLoadingTheme = false;
      });
    }
  }

  @override
  void dispose() {
    _asyncGeneration++;
    _previewBrokerRepo.dispose();
    _previewWatchlistRepo.dispose();
    _previewOrderRepo.dispose();
    _previewDecisionRepo.dispose();
    _previewNotificationRepo.dispose();
    if (_ownsController) {
      _themeController?.dispose();
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    if (_isLoadingTheme || _themeController == null) {
      return const MaterialApp(
        debugShowCheckedModeBanner: false,
        home: Scaffold(body: Center(child: CircularProgressIndicator())),
      );
    }

    final controller = _themeController!;

    return ThemeScope(
      controller: controller,
      child: ListenableBuilder(
        listenable: controller,
        builder: (context, _) {
          return MaterialApp(
            title: 'WiseInvestor — User Dashboard Preview',
            debugShowCheckedModeBanner: false,
            theme: UserTheme.light,
            darkTheme: UserTheme.dark,
            themeMode: controller.themeMode,
            home: UserDashboardScaffold(
              profile: UserDashboardPreviewApp.demoProfile,
              environmentLabel: 'preview',
              repository:
                  widget.repository ?? const MockUserDashboardRepository(),
              marketRepository: _previewMarketRepo,
              watchlistRepository: _previewWatchlistRepo,
              orderRepository: _previewOrderRepo,
              recommendationRepository: _previewRecommendationRepo,
              decisionRepository: _previewDecisionRepo,
              notificationRepository: _previewNotificationRepo,
              brokerGateway: const SimulatedBrokerGateway(),
              brokerRepository: _previewBrokerRepo,
              portfolioRepository: _previewPortfolioRepo,
              clock: widget.clock,
              sidebarFooterLabel: 'Preview Mode (Unauthenticated)',
              appBarActions: const <Widget>[
                Padding(
                  padding: EdgeInsets.only(right: AppSpacing.s12),
                  child: AppStatusBadge(
                    label: 'Preview Mode',
                    variant: AppStatusVariant.warning,
                    icon: Icon(Icons.visibility_outlined),
                    semanticsLabel: 'Demo preview mode, not authenticated',
                  ),
                ),
              ],
              topBanner: const AppFeedbackBanner(
                title: UserDashboardPreviewApp.previewIndicatorText,
                message: 'Local development preview using deterministic mock data. No login session or backend server is connected.',
                variant: AppFeedbackVariant.warning,
              ),
            ),
          );
        },
      ),
    );
  }
}
