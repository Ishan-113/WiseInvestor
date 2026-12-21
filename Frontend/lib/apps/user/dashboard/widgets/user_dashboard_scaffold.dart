import 'package:material_ui/material_ui.dart';

import '../../../../core/authentication/auth_service.dart';
import '../../../../core/network/api_client.dart';
import '../../../../core/organizations/organization_context_controller.dart';
import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../../../../shared/themes/theme_scope.dart';
import '../../account/data/api_broker_repository.dart';
import '../../account/data/api_user_profile_repository.dart';
import '../../account/screens/account_workspace.dart';
import '../../account/screens/help_support_screen.dart';
import '../../account/screens/subscription_screen.dart';
import '../../markets/data/api_market_repository.dart';
import '../../markets/data/market_repository.dart';
import '../../markets/models/market_models.dart';
import '../../markets/screens/instrument_detail_screen.dart';
import '../../markets/screens/markets_workspace.dart';
import '../../notifications/data/notification_repository.dart';
import '../../notifications/screens/notifications_screen.dart';
import '../../portfolio/data/api_broker_portfolio_repository.dart';
import '../../portfolio/data/broker_portfolio_repository.dart';
import '../../portfolio/widgets/broker_portfolio_workspace.dart';
import '../../recommendations/data/api_recommendation_repository.dart';
import '../../recommendations/data/recommendation_repository.dart';
import '../../recommendations/data/suggestion_decision_repository.dart';
import '../../recommendations/models/recommendation_models.dart';
import '../../recommendations/screens/recommendation_detail_screen.dart';
import '../../recommendations/screens/suggestions_workspace.dart';
import '../../recommendations/widgets/recommendations_preview_section.dart';
import '../../shared/broker_auth_launcher.dart';
import '../../shared/broker_boundary.dart';
import '../../trading/data/api_order_repository.dart';
import '../../trading/data/order_repository.dart';
import '../../trading/screens/orders_and_activity_workspace.dart';
import '../../watchlist/data/api_watchlist_repository.dart';
import '../../watchlist/data/watchlist_repository.dart';
import '../../watchlist/screens/watchlist_workspace.dart';
import '../data/api_user_dashboard_repository.dart';
import '../data/mock_user_dashboard_repository.dart';
import '../models/user_dashboard_models.dart';
import '../utils/inr_formatter.dart';
import 'active_executions_section.dart';
import 'asset_allocation_section.dart';
import 'broker_status_card.dart';
import 'dashboard_header.dart' show UserDisplayProfile;
import 'market_watchlist_section.dart';
import 'my_positions_section.dart';
import 'portfolio_overview_section.dart';
import 'portfolio_performance_section.dart';
import 'recent_activity_section.dart';

/// Shared presentation shell for the User App.
///
/// Hosts the 7 main User App navigation items (Dashboard, Recommendations,
/// My Trades, Market, Watchlist, Subscription, Help & Support) plus the
/// top-right Notification Bell and Account Menu, and is reused by both the
/// authenticated production [UserHomeScreen] and [UserDashboardPreviewApp].
class UserDashboardScaffold extends StatefulWidget {
  const UserDashboardScaffold({
    super.key,
    required this.profile,
    required this.environmentLabel,
    this.apiClient,
    this.repository,
    this.marketRepository,
    this.watchlistRepository,
    this.orderRepository,
    this.recommendationRepository,
    this.decisionRepository,
    this.notificationRepository,
    this.brokerGateway,
    this.brokerRepository,
    this.authLauncher,
    this.portfolioRepository,
    this.userProfileRepository,
    this.organizationContext,
    this.authService,
    this.clock,
    this.appBarActions,
    this.topBanner,
    this.sidebarFooterLabel = 'WiseInvestor Account',
  });

  final UserDisplayProfile profile;
  final String environmentLabel;
  final ApiClient? apiClient;
  final UserDashboardRepository? repository;
  final MarketRepository? marketRepository;
  final WatchlistRepository? watchlistRepository;
  final OrderRepository? orderRepository;
  final RecommendationRepository? recommendationRepository;
  final SuggestionDecisionRepository? decisionRepository;
  final NotificationRepository? notificationRepository;
  final BrokerGateway? brokerGateway;
  final BrokerConnectionRepository? brokerRepository;
  final BrokerAuthLauncher? authLauncher;
  final BrokerPortfolioRepository? portfolioRepository;
  final UserProfileRepository? userProfileRepository;
  final OrganizationContextController? organizationContext;
  final AuthService? authService;
  final DateTime Function()? clock;
  final List<Widget>? appBarActions;
  final Widget? topBanner;
  final String? sidebarFooterLabel;

  @override
  State<UserDashboardScaffold> createState() => _UserDashboardScaffoldState();
}

class _UserDashboardScaffoldState extends State<UserDashboardScaffold> {
  static const String _navDashboard = 'dashboard';
  static const String _navSuggestions = 'suggestions';
  static const String _navMarkets = 'markets';
  static const String _navWatchlist = 'watchlist';
  static const String _navMyTrades = 'my_trades';
  static const String _navAccount = 'account';
  static const String _navSubscription = 'subscription';
  static const String _navHelpSupport = 'help_support';

  static const List<AppNavItem> _navItems = <AppNavItem>[
    AppNavItem(
      id: _navDashboard,
      label: 'Dashboard',
      icon: Icons.dashboard_outlined,
      activeIcon: Icons.dashboard_rounded,
    ),
    AppNavItem(
      id: _navSuggestions,
      label: 'Recommendations',
      icon: Icons.lightbulb_outline_rounded,
      activeIcon: Icons.lightbulb_rounded,
    ),
    AppNavItem(
      id: _navMyTrades,
      label: 'My Trades',
      icon: Icons.receipt_long_outlined,
      activeIcon: Icons.receipt_long_rounded,
    ),
    AppNavItem(
      id: _navMarkets,
      label: 'Market',
      icon: Icons.candlestick_chart_outlined,
      activeIcon: Icons.candlestick_chart_rounded,
    ),
    AppNavItem(
      id: _navWatchlist,
      label: 'Watchlist',
      icon: Icons.bookmark_border_rounded,
      activeIcon: Icons.bookmark_rounded,
    ),
    AppNavItem(
      id: _navSubscription,
      label: 'Subscription',
      icon: Icons.workspace_premium_outlined,
      activeIcon: Icons.workspace_premium_rounded,
    ),
    AppNavItem(
      id: _navHelpSupport,
      label: 'Help & Support',
      icon: Icons.headset_mic_outlined,
      activeIcon: Icons.headset_mic_rounded,
    ),
  ];

  static const List<String> _mobilePrimaryNavIds = <String>[
    _navDashboard,
    _navSuggestions,
    _navMyTrades,
    _navMarkets,
  ];

  late UserDashboardRepository _repository;
  late MarketRepository _marketRepository;
  late WatchlistRepository _watchlistRepository;
  late OrderRepository _orderRepository;
  late RecommendationRepository _recommendationRepository;
  late SuggestionDecisionRepository _decisionRepository;
  late NotificationRepository _notificationRepository;
  late BrokerConnectionRepository _brokerRepository;
  late BrokerPortfolioRepository _portfolioRepository;
  UserProfileRepository? _profileRepository;

  bool _ownsMarketRepository = false;
  bool _ownsWatchlistRepository = false;
  bool _ownsOrderRepository = false;
  bool _ownsRecommendationRepository = false;
  bool _ownsDecisionRepository = false;
  bool _ownsNotificationRepository = false;
  bool _ownsBrokerRepository = false;

  UserDashboardSnapshot? _snapshot;
  int? _lastOrganizationId;
  late List<WiseRecommendation> _recommendations;
  Object? _loadError;
  bool _isInitialLoading = false;
  bool _isRefreshing = false;
  bool _demoNoticeDismissed = false;
  String _selectedNavId = _navDashboard;
  UserDisplayProfile? _localProfileDraft;

  ActivityWorkspaceTab _activityTab = ActivityWorkspaceTab.all;

  @override
  void initState() {
    super.initState();
    _lastOrganizationId = widget.organizationContext?.selectedOrganization?.id;
    widget.organizationContext?.addListener(_onOrganizationContextChanged);
    _initRepositories();
    _loadInitialData();
  }

  void _onOrganizationContextChanged() {
    if (!mounted) return;
    final nextOrgId = widget.organizationContext?.selectedOrganization?.id;
    if (nextOrgId == _lastOrganizationId) return;
    _lastOrganizationId = nextOrgId;
    setState(() {
      _snapshot = null;
      _loadError = null;
    });
    if (_brokerRepository is ApiBrokerConnectionRepository) {
      _brokerRepository.refresh();
    }
    _loadInitialDashboard();
  }

  void _initRepositories() {
    final client = widget.apiClient;
    int? orgIdProvider() =>
        widget.organizationContext?.selectedOrganization?.id;

    _repository =
        widget.repository ??
        (client != null
            ? ApiUserDashboardRepository(
                apiClient: client,
                organizationIdProvider: orgIdProvider,
              )
            : const EmptyUserDashboardRepository());

    if (widget.marketRepository != null) {
      _marketRepository = widget.marketRepository!;
      _ownsMarketRepository = false;
    } else if (client != null) {
      _marketRepository = ApiMarketRepository(apiClient: client);
      _ownsMarketRepository = true;
    } else {
      _marketRepository = const EmptyMarketRepository();
      _ownsMarketRepository = false;
    }

    if (widget.watchlistRepository != null) {
      _watchlistRepository = widget.watchlistRepository!;
      _ownsWatchlistRepository = false;
    } else if (client != null) {
      _watchlistRepository = ApiWatchlistRepository(
        apiClient: client,
        marketRepository: _marketRepository,
        clock: widget.clock,
      );
      _ownsWatchlistRepository = true;
    } else {
      _watchlistRepository = EmptyWatchlistRepository();
      _ownsWatchlistRepository = true;
    }

    if (widget.orderRepository != null) {
      _orderRepository = widget.orderRepository!;
      _ownsOrderRepository = false;
    } else if (client != null) {
      _orderRepository = ApiOrderRepository(
        apiClient: client,
        clock: widget.clock,
      );
      _ownsOrderRepository = true;
    } else {
      _orderRepository = EmptyOrderRepository();
      _ownsOrderRepository = true;
    }

    if (widget.recommendationRepository != null) {
      _recommendationRepository = widget.recommendationRepository!;
      _ownsRecommendationRepository = false;
    } else if (client != null) {
      _recommendationRepository = ApiRecommendationRepository(
        apiClient: client,
        clock: widget.clock,
      );
      _ownsRecommendationRepository = true;
    } else {
      _recommendationRepository = const EmptyRecommendationRepository();
      _ownsRecommendationRepository = false;
    }

    if (widget.decisionRepository != null) {
      _decisionRepository = widget.decisionRepository!;
      _ownsDecisionRepository = false;
    } else {
      _decisionRepository = LocalSuggestionDecisionRepository(
        persistToStorage: client != null,
        clock: widget.clock,
      );
      _ownsDecisionRepository = true;
    }

    if (widget.notificationRepository != null) {
      _notificationRepository = widget.notificationRepository!;
      _ownsNotificationRepository = false;
    } else if (client != null) {
      _notificationRepository = ApiNotificationRepository(
        apiClient: client,
        clock: widget.clock,
      );
      _ownsNotificationRepository = true;
    } else {
      _notificationRepository = EmptyNotificationRepository();
      _ownsNotificationRepository = true;
    }

    if (widget.brokerRepository != null) {
      _brokerRepository = widget.brokerRepository!;
      _ownsBrokerRepository = false;
    } else if (client != null) {
      _brokerRepository = ApiBrokerConnectionRepository(
        apiClient: client,
        clock: widget.clock,
        organizationIdProvider: () =>
            widget.organizationContext?.selectedOrganization?.id,
      );
      _ownsBrokerRepository = true;
    } else {
      _brokerRepository = EmptyBrokerConnectionRepository();
      _ownsBrokerRepository = true;
    }

    _portfolioRepository =
        widget.portfolioRepository ??
        (client != null
            ? ApiBrokerPortfolioRepository(
                apiClient: client,
                clock: widget.clock,
                organizationIdProvider: orgIdProvider,
              )
            : EmptyBrokerPortfolioRepository(clock: widget.clock));

    _profileRepository =
        widget.userProfileRepository ??
        (client != null
            ? ApiUserProfileRepository(
                apiClient: client,
                authService: widget.authService,
              )
            : null);
  }

  String _decisionUserKey() {
    final email = widget.profile.email?.trim();
    if (email != null && email.isNotEmpty) return email;
    final name = widget.profile.displayName?.trim();
    if (name != null && name.isNotEmpty) return name;
    return 'default';
  }

  void _loadInitialData() {
    _recommendations = _recommendationRepository.getInitialRecommendations();
    _watchlistRepository.load();
    _decisionRepository.loadForUser(_decisionUserKey());

    if (_notificationRepository is ApiNotificationRepository) {
      _notificationRepository.refresh();
    }
    if (_brokerRepository is ApiBrokerConnectionRepository) {
      _brokerRepository.refresh();
    }
    if (_marketRepository is ApiMarketRepository) {
      _marketRepository.fetchOverview();
    }
    if (_orderRepository is ApiOrderRepository) {
      _orderRepository.refresh();
    }

    _recommendationRepository
        .fetchRecommendations()
        .then((items) {
          if (!mounted) return;
          setState(() => _recommendations = items);
        })
        .catchError((_) {});

    _snapshot = _repository.getInitialSnapshot();
    if (_snapshot == null) {
      _loadInitialDashboard();
    }
  }

  void _disposeOwnedRepositories() {
    if (_ownsMarketRepository && _marketRepository is ChangeNotifier) {
      (_marketRepository as ChangeNotifier).dispose();
    }
    if (_ownsWatchlistRepository) {
      _watchlistRepository.dispose();
    }
    if (_ownsOrderRepository) {
      _orderRepository.dispose();
    }
    if (_ownsRecommendationRepository &&
        _recommendationRepository is ChangeNotifier) {
      (_recommendationRepository as ChangeNotifier).dispose();
    }
    if (_ownsDecisionRepository) {
      _decisionRepository.dispose();
    }
    if (_ownsNotificationRepository) {
      _notificationRepository.dispose();
    }
    if (_ownsBrokerRepository) {
      _brokerRepository.dispose();
    }
  }

  @override
  void didUpdateWidget(covariant UserDashboardScaffold oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.organizationContext != oldWidget.organizationContext) {
      oldWidget.organizationContext?.removeListener(
        _onOrganizationContextChanged,
      );
      widget.organizationContext?.addListener(_onOrganizationContextChanged);
      _lastOrganizationId =
          widget.organizationContext?.selectedOrganization?.id;
    }
    if (widget.profile != oldWidget.profile) {
      _localProfileDraft = null;
      _decisionRepository.loadForUser(_decisionUserKey());
    }
    final changedRepo =
        widget.apiClient != oldWidget.apiClient ||
        widget.repository != oldWidget.repository ||
        widget.marketRepository != oldWidget.marketRepository ||
        widget.watchlistRepository != oldWidget.watchlistRepository ||
        widget.orderRepository != oldWidget.orderRepository ||
        widget.recommendationRepository != oldWidget.recommendationRepository ||
        widget.decisionRepository != oldWidget.decisionRepository ||
        widget.notificationRepository != oldWidget.notificationRepository ||
        widget.brokerGateway != oldWidget.brokerGateway ||
        widget.brokerRepository != oldWidget.brokerRepository ||
        widget.portfolioRepository != oldWidget.portfolioRepository ||
        widget.userProfileRepository != oldWidget.userProfileRepository ||
        widget.organizationContext != oldWidget.organizationContext;

    if (changedRepo) {
      _disposeOwnedRepositories();
      _initRepositories();
      _loadError = null;
      _loadInitialData();
    }
  }

  @override
  void dispose() {
    widget.organizationContext?.removeListener(_onOrganizationContextChanged);
    _disposeOwnedRepositories();
    super.dispose();
  }

  int _dashboardRequest = 0;

  Future<void> _loadInitialDashboard() async {
    final request = ++_dashboardRequest;
    setState(() {
      _isInitialLoading = true;
      _loadError = null;
    });
    try {
      final snapshot = await _repository.fetchDashboard();
      if (!mounted || request != _dashboardRequest) return;
      setState(() {
        _snapshot = snapshot;
        _isInitialLoading = false;
      });
    } catch (error) {
      if (!mounted || request != _dashboardRequest) return;
      setState(() {
        _loadError = error;
        _isInitialLoading = false;
      });
    }
  }

  Future<void> _refreshDashboard() async {
    if (_isRefreshing) return;
    setState(() {
      _isRefreshing = true;
      _loadError = null;
    });
    try {
      final results = await Future.wait<dynamic>(<Future<dynamic>>[
        _loadInitialDashboard(),
        _brokerRepository.refresh(),
        _recommendationRepository.fetchRecommendations(),
        _orderRepository.refresh(),
        _notificationRepository.refresh(),
        _watchlistRepository.load(),
      ]);
      if (!mounted) return;
      setState(() {
        _recommendations = results[2] as List<WiseRecommendation>;
        _isRefreshing = false;
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _loadError = error;
        _isRefreshing = false;
      });
    }
  }

  void _reloadBrokerData() {
    _loadInitialDashboard();
    if (_marketRepository is ApiMarketRepository) {
      _marketRepository.fetchOverview();
    }
  }

  void _selectNav(String navId) {
    if (navId == _navDashboard && _selectedNavId == _navAccount) {
      _reloadBrokerData();
    }
    setState(() {
      _selectedNavId = navId;
      if (navId == _navMyTrades) {
        _activityTab = ActivityWorkspaceTab.all;
      }
    });
  }

  void _openInstrumentDetail(MarketInstrument instrument) {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (context) => InstrumentDetailScreen(
          instrument: instrument,
          watchlistRepository: _watchlistRepository,
          recommendationRepository: _recommendationRepository,
          decisionRepository: _decisionRepository,
          onSelectRecommendation: _openRecommendationDetail,
          clock: widget.clock,
        ),
      ),
    );
  }

  void _openRecommendationDetail(WiseRecommendation recommendation) {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (context) => RecommendationDetailScreen(
          recommendation: recommendation,
          recommendationRepository: _recommendationRepository,
          decisionRepository: _decisionRepository,
          brokerRepository: _brokerRepository,
          orderRepository: _orderRepository,
          onOpenAccount: () => _selectNav(_navAccount),
          onOpenOrders: () => _openActivityOrders(ActivityWorkspaceTab.active),
          clock: widget.clock,
        ),
      ),
    );
  }

  Future<void> _openRecommendationById(int recommendationId) async {
    WiseRecommendation? found;
    for (final rec in _recommendations) {
      if (rec.id == recommendationId) {
        found = rec;
        break;
      }
    }
    found ??= await _recommendationRepository.fetchById(recommendationId);
    if (!mounted) return;
    if (found != null) {
      _openRecommendationDetail(found);
      return;
    }
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(
          'Recommendation #$recommendationId is currently unavailable.',
        ),
      ),
    );
  }

  void _openNotificationsScreen() {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (context) => NotificationsScreen(
          notificationRepository: _notificationRepository,
          onOpenSuggestion: _openRecommendationById,
          onOpenTrades: () => _selectNav(_navMyTrades),
          onOpenAccount: () => _selectNav(_navAccount),
          onOpenPreferences: () => _selectNav(_navAccount),
        ),
      ),
    );
  }

  void _openBrokerPortfolioScreen(UserDashboardSnapshot snapshot) {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (context) => Scaffold(
          appBar: AppBar(title: const Text('Broker Holdings & Funds')),
          body: SingleChildScrollView(
            padding: const EdgeInsets.all(AppSpacing.s24),
            child: Align(
              alignment: Alignment.topCenter,
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 1120),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    BrokerPortfolioWorkspace(
                      brokerRepository: _brokerRepository,
                      portfolioRepository: _portfolioRepository,
                      onOpenAccount: () {
                        Navigator.of(context).pop();
                        _selectNav(_navAccount);
                      },
                    ),
                    const SizedBox(height: AppSpacing.s16),
                    PortfolioPerformanceSection(
                      performanceByTimeframe: snapshot.performanceByTimeframe,
                    ),
                    if (snapshot.allocations.isNotEmpty) ...[
                      const SizedBox(height: AppSpacing.s16),
                      AssetAllocationSection(allocations: snapshot.allocations),
                      const SizedBox(height: AppSpacing.s16),
                      _AllocationHoldingsTable(
                        allocations: snapshot.allocations,
                      ),
                    ],
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }

  void _openInstrumentBySymbol(String symbol) {
    final inst = _marketRepository.findBySymbol(symbol);
    if (inst != null) {
      _openInstrumentDetail(inst);
      return;
    }
    if (_watchlistRepository.isWatched(symbol)) {
      final normalized = symbol.trim().toUpperCase();
      _openInstrumentDetail(
        MarketInstrument(
          id: 0,
          tradingSymbol: normalized,
          underlyingSymbol: normalized,
          name: normalized,
          exchangeCode: 'NSE',
          supportedExchanges: const <String>['NSE'],
          category: InstrumentCategory.equity,
          instrumentType: 'EQ',
          segment: 'EQUITY',
          sector: 'Watchlist',
          lastPrice: 0,
          openPrice: 0,
          highPrice: 0,
          lowPrice: 0,
          previousClose: 0,
          volume: 0,
          hasQuote: false,
          isSimulated: _watchlistRepository.isSimulatedMode,
        ),
      );
      return;
    }
    _selectNav(_navMarkets);
  }

  void _openActivityOrders(ActivityWorkspaceTab tab) {
    setState(() {
      _selectedNavId = _navMyTrades;
      _activityTab = tab;
    });
  }

  bool _shouldUseSharedWatchlist(UserDashboardSnapshot snapshot) {
    return widget.watchlistRepository != null ||
        _watchlistRepository is! EmptyWatchlistRepository ||
        !snapshot.isDemo;
  }

  List<WatchlistItem> _buildUnifiedWatchlist(UserDashboardSnapshot snapshot) {
    if (!_shouldUseSharedWatchlist(snapshot)) {
      return snapshot.watchlist;
    }

    final snapshotBySymbol = <String, WatchlistItem>{
      for (final item in snapshot.watchlist)
        item.symbol.trim().toUpperCase(): item,
    };

    return _watchlistRepository.entries
        .map((entry) {
          final symbol = entry.tradingSymbol.trim().toUpperCase();
          final inst = _marketRepository.findBySymbol(symbol);
          final snapItem = snapshotBySymbol[symbol];

          if (inst != null && inst.hasQuote) {
            return WatchlistItem(
              symbol: inst.tradingSymbol,
              name: inst.name,
              exchange: inst.exchangeCode,
              sector: inst.sector,
              price: inst.lastPrice,
              dayChangeAmount: inst.changeAmount,
              dayChangePercent: inst.changePercent,
              hasQuote: true,
            );
          }

          if (snapItem != null && snapItem.hasQuote) {
            return WatchlistItem(
              symbol: snapItem.symbol,
              name: inst?.name ?? snapItem.name,
              exchange: inst?.exchangeCode ?? snapItem.exchange,
              sector: inst?.sector ?? snapItem.sector,
              price: snapItem.price,
              dayChangeAmount: snapItem.dayChangeAmount,
              dayChangePercent: snapItem.dayChangePercent,
              hasQuote: true,
            );
          }

          if (inst != null) {
            return WatchlistItem(
              symbol: inst.tradingSymbol,
              name: inst.name,
              exchange: inst.exchangeCode,
              sector: inst.sector,
              price: 0,
              dayChangeAmount: 0,
              dayChangePercent: 0,
              hasQuote: false,
            );
          }

          if (snapItem != null) {
            return snapItem;
          }

          return WatchlistItem(
            symbol: symbol,
            name: symbol,
            exchange: 'NSE',
            sector: 'Watchlist',
            price: 0,
            dayChangeAmount: 0,
            dayChangePercent: 0,
            hasQuote: false,
          );
        })
        .toList(growable: false);
  }

  List<ActivityTransaction> _buildMergedRecentActivity(
    UserDashboardSnapshot snapshot,
  ) {
    final items = <ActivityTransaction>[];

    for (final dec in _decisionRepository.allDecisions) {
      items.add(
        ActivityTransaction(
          id: 'DEC-${dec.recommendationId}-${dec.acceptedVersion}',
          type: ActivityType.suggestion,
          instrumentName: dec.title ?? dec.recommendationCode,
          instrumentSymbol: dec.underlyingSymbol ?? dec.recommendationCode,
          dateLabel: InrFormatter.formatTimestamp(dec.decidedAt),
          amount: null,
          quantityLabel: 'Recommendation ${dec.decision.label}',
          statusLabel: dec.decision.label,
          timestamp: dec.decidedAt,
        ),
      );
    }

    for (final exec in _orderRepository.strategyExecutions) {
      final hasSameExecution = snapshot.recentActivity.any(
        (existing) => existing.id == exec.id,
      );
      if (hasSameExecution) continue;
      final lotText = exec.totalLots != null
          ? '${exec.totalLots} lot${exec.totalLots == 1 ? '' : 's'} • '
          : '';
      items.add(
        ActivityTransaction(
          id: 'EXE-${exec.id}',
          type: ActivityType.execution,
          instrumentName: exec.strategyName,
          instrumentSymbol: exec.underlyingSymbol,
          dateLabel: InrFormatter.formatTimestamp(exec.initiatedAt),
          amount: exec.actualNetPnl,
          quantityLabel:
              '$lotText${exec.legs.length} leg${exec.legs.length == 1 ? '' : 's'}',
          statusLabel: exec.status.label,
          timestamp: exec.initiatedAt,
        ),
      );
    }

    items.addAll(snapshot.recentActivity);

    items.sort((a, b) {
      final at = a.timestamp;
      final bt = b.timestamp;
      if (at != null && bt != null) return bt.compareTo(at);
      if (at != null) return -1;
      if (bt != null) return 1;
      return 0;
    });

    return items;
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;
    final themeController = ThemeScope.maybeOf(context);
    final isMobileLayout =
        AppBreakpoints.getScreenType(MediaQuery.sizeOf(context).width) ==
        AppScreenType.mobile;

    final notificationBell = ListenableBuilder(
      listenable: _notificationRepository,
      builder: (context, _) {
        final unread = _notificationRepository.unreadCount;
        return Semantics(
          button: true,
          label: unread > 0 ? 'Notifications, $unread unread' : 'Notifications',
          child: IconButton(
            tooltip: 'Notifications',
            onPressed: _openNotificationsScreen,
            icon: Badge(
              isLabelVisible: unread > 0,
              label: Text(unread > 99 ? '99+' : '$unread'),
              child: const Icon(Icons.notifications_outlined),
            ),
          ),
        );
      },
    );

    final appBar = AppBar(
      title: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Container(
            width: 28,
            height: 28,
            decoration: BoxDecoration(
              color: palette.interactiveContainer,
              borderRadius: AppRadius.smallAll,
            ),
            child: Icon(
              Icons.trending_up_rounded,
              size: 18,
              color: palette.onInteractiveContainer,
            ),
          ),
          const SizedBox(width: AppSpacing.s8),
          const Flexible(
            child: Text('WiseInvestor', overflow: TextOverflow.ellipsis),
          ),
        ],
      ),
      actions: <Widget>[
        if (!isMobileLayout && themeController != null)
          IconButton(
            tooltip: isDark ? 'Switch to light theme' : 'Switch to dark theme',
            onPressed: () {
              themeController.setThemeMode(
                isDark ? ThemeMode.light : ThemeMode.dark,
              );
            },
            icon: Icon(
              isDark ? Icons.light_mode_outlined : Icons.dark_mode_outlined,
            ),
          ),
        if (!isMobileLayout)
          IconButton(
            tooltip: 'Refresh dashboard data',
            onPressed: _isRefreshing ? null : _refreshDashboard,
            icon: _isRefreshing
                ? const SizedBox(
                    width: 18,
                    height: 18,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                : const Icon(Icons.refresh_rounded),
          ),
        notificationBell,
        ...?widget.appBarActions,
        Padding(
          padding: const EdgeInsets.only(right: AppSpacing.s8),
          child: Semantics(
            button: true,
            label: 'Account menu',
            child: PopupMenuButton<String>(
              tooltip: 'Account menu',
              offset: const Offset(0, 44),
              icon: const Icon(Icons.account_circle_outlined),
              onSelected: (value) {
                switch (value) {
                  case 'account_settings':
                    _selectNav(_navAccount);
                    break;
                  case 'sign_out':
                    widget.authService?.logout();
                    break;
                }
              },
              itemBuilder: (context) => <PopupMenuEntry<String>>[
                PopupMenuItem<String>(
                  value: 'account_settings',
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Icon(
                        Icons.manage_accounts_outlined,
                        size: 18,
                        color: palette.textPrimary,
                      ),
                      const SizedBox(width: AppSpacing.s12),
                      const Text('Account Settings'),
                    ],
                  ),
                ),
                if (widget.authService != null)
                  PopupMenuItem<String>(
                    value: 'sign_out',
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Icon(
                          Icons.logout_outlined,
                          size: 18,
                          color: palette.textPrimary,
                        ),
                        const SizedBox(width: AppSpacing.s12),
                        const Text('Sign Out'),
                      ],
                    ),
                  ),
              ],
            ),
          ),
        ),
      ],
    );

    final navHeader = Padding(
      padding: const EdgeInsets.all(AppSpacing.s16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(
            'Investment Workspace',
            style: theme.textTheme.labelLarge?.copyWith(
              color: palette.textPrimary,
            ),
          ),
          const SizedBox(height: 2),
          Text(
            'Trading workspace',
            style: theme.textTheme.labelSmall?.copyWith(
              color: palette.textSecondary,
            ),
          ),
        ],
      ),
    );

    final sidebarFooterLabel = widget.sidebarFooterLabel;
    final navFooter = sidebarFooterLabel == null
        ? null
        : Padding(
            padding: const EdgeInsets.all(AppSpacing.s16),
            child: Row(
              children: [
                Icon(
                  Icons.verified_user_outlined,
                  size: 16,
                  color: palette.textSecondary,
                ),
                const SizedBox(width: AppSpacing.s8),
                Expanded(
                  child: Text(
                    sidebarFooterLabel,
                    overflow: TextOverflow.ellipsis,
                    style: theme.textTheme.labelSmall?.copyWith(
                      color: palette.textSecondary,
                    ),
                  ),
                ),
              ],
            ),
          );

    return LayoutBuilder(
      builder: (context, constraints) {
        final screenType = AppBreakpoints.getScreenType(constraints.maxWidth);
        final isDesktop = screenType == AppScreenType.desktop;

        return AppResponsiveNav(
          appBar: appBar,
          items: _navItems,
          selectedId: _selectedNavId,
          onItemSelected: _selectNav,
          mobilePrimaryIds: _mobilePrimaryNavIds,
          header: isDesktop ? navHeader : null,
          footer: isDesktop ? navFooter : null,
          body: _buildBody(context),
        );
      },
    );
  }

  Widget _buildBody(BuildContext context) {
    if (_isInitialLoading && _snapshot == null) {
      return const AppDashboardSkeleton(
        message: 'Loading investment dashboard...',
      );
    }

    if (_loadError != null && _snapshot == null) {
      return Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 480),
          child: AppErrorState(
            title: 'Unable to Load Dashboard',
            description: 'We could not retrieve your portfolio summary from the backend. Please try again.',
            onRetry: _loadInitialDashboard,
          ),
        ),
      );
    }

    final snapshot = _snapshot;
    if (snapshot == null) {
      return const SizedBox.shrink();
    }

    if (_selectedNavId == _navSubscription) {
      return const SubscriptionScreen(embedded: true);
    }

    return LayoutBuilder(
      builder: (context, constraints) {
        final screenType = AppBreakpoints.getScreenType(
          MediaQuery.sizeOf(context).width,
        );
        final horizontalPadding = screenType == AppScreenType.mobile
            ? AppSpacing.s16
            : AppSpacing.s24;
        final verticalPadding = screenType == AppScreenType.mobile
            ? AppSpacing.s8
            : AppSpacing.s12;

        return RefreshIndicator(
          onRefresh: _refreshDashboard,
          child: SingleChildScrollView(
            physics: const AlwaysScrollableScrollPhysics(),
            child: Align(
              alignment: Alignment.topCenter,
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 1200),
                child: Padding(
                  padding: EdgeInsets.symmetric(
                    horizontal: horizontalPadding,
                    vertical: verticalPadding,
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      if (widget.topBanner != null) ...[
                        widget.topBanner!,
                        const SizedBox(height: AppSpacing.s16),
                      ],
                      if (_selectedNavId == _navDashboard) ...[
                        if (_loadError != null ||
                            snapshot.errorMessage != null) ...[
                          const SizedBox(height: AppSpacing.s8),
                          AppFeedbackBanner(
                            title: 'Backend Sync Notice',
                            message: snapshot.errorMessage ?? 'Could not refresh dashboard figures. Check backend connectivity and retry.',
                            variant: AppFeedbackVariant.warning,
                            action: AppButton(
                              text: 'Retry',
                              variant: AppButtonVariant.outlined,
                              size: AppButtonSize.small,
                              onPressed: _refreshDashboard,
                            ),
                          ),
                          const SizedBox(height: AppSpacing.s8),
                        ],
                      ],
                      _buildActiveSectionContent(
                        context,
                        snapshot: snapshot,
                        availableWidth:
                            constraints.maxWidth - (horizontalPadding * 2),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        );
      },
    );
  }

  Widget _buildActiveSectionContent(
    BuildContext context, {
    required UserDashboardSnapshot snapshot,
    required double availableWidth,
  }) {
    final isWideDesktop = availableWidth >= 900;
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;
    final showDemoNotice =
        snapshot.isDemo &&
        !_demoNoticeDismissed &&
        snapshot.dataNotice.trim().isNotEmpty;

    return switch (_selectedNavId) {
      _navSuggestions => SuggestionsWorkspace(
        recommendationRepository: _recommendationRepository,
        decisionRepository: _decisionRepository,
        brokerRepository: _brokerRepository,
        orderRepository: _orderRepository,
        onOpenAccount: () => _selectNav(_navAccount),
        onOpenTrades: () => _selectNav(_navMyTrades),
        clock: widget.clock,
      ),
      _navMarkets => MarketsWorkspace(
        marketRepository: _marketRepository,
        watchlistRepository: _watchlistRepository,
        onOpenInstrument: _openInstrumentDetail,
      ),
      _navWatchlist => WatchlistWorkspace(
        watchlistRepository: _watchlistRepository,
        marketRepository: _marketRepository,
        recommendationRepository: _recommendationRepository,
        decisionRepository: _decisionRepository,
        onOpenInstrument: _openInstrumentDetail,
        onOpenMarkets: () => _selectNav(_navMarkets),
        onSelectRecommendation: _openRecommendationDetail,
        clock: widget.clock,
      ),
      _navMyTrades => OrdersAndActivityWorkspace(
        orderRepository: _orderRepository,
        brokerRepository: _brokerRepository,
        initialTab: _activityTab,
        onOpenSuggestion: _openRecommendationById,
        clock: widget.clock,
      ),
      _navAccount => AccountWorkspace(
        profile: _localProfileDraft ?? widget.profile,
        environmentLabel: widget.environmentLabel,
        brokerRepository: _brokerRepository,
        notificationRepository: _notificationRepository,
        profileRepository: _profileRepository,
        authLauncher: widget.authLauncher,
        authService: widget.authService,
        themeController: ThemeScope.maybeOf(context),
        hasLocalProfileDraft: _localProfileDraft != null,
        onProfileDraftSaved: (updated) {
          setState(() => _localProfileDraft = updated);
        },
        onProfileDraftReset: () {
          setState(() => _localProfileDraft = null);
        },
        onDashboard: () => _selectNav(_navDashboard),
        onOpenPortfolio: () => _openBrokerPortfolioScreen(snapshot),
      ),
      _navHelpSupport => const HelpSupportScreen(),
      _ => Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (showDemoNotice) ...[
            const SizedBox(height: AppSpacing.s8),
            Builder(
              builder: (context) {
                final isMobileBanner =
                    AppBreakpoints.getScreenType(
                      MediaQuery.sizeOf(context).width,
                    ) ==
                    AppScreenType.mobile;
                return Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: AppSpacing.s12,
                    vertical: AppSpacing.s4,
                  ),
                  decoration: BoxDecoration(
                    color: palette.surfaceSubtle,
                    borderRadius: AppRadius.smallAll,
                    border: Border.all(color: palette.border),
                  ),
                  child: Row(
                    children: [
                      Icon(
                        Icons.info_outline_rounded,
                        size: 16,
                        color: palette.textMuted,
                      ),
                      const SizedBox(width: AppSpacing.s8),
                      Expanded(
                        child: Text(
                          snapshot.dataNotice,
                          maxLines: isMobileBanner ? 1 : 2,
                          overflow: TextOverflow.ellipsis,
                          style: Theme.of(context).textTheme.labelSmall
                              ?.copyWith(color: palette.textSecondary),
                        ),
                      ),
                      if (isMobileBanner)
                        TextButton(
                          onPressed: () {
                            showDialog<void>(
                              context: context,
                              builder: (dialogContext) => AlertDialog(
                                title: const Text('Demo Market Data'),
                                content: Text(snapshot.dataNotice),
                                actions: [
                                  TextButton(
                                    onPressed: () =>
                                        Navigator.of(dialogContext).pop(),
                                    child: const Text('Close'),
                                  ),
                                ],
                              ),
                            );
                          },
                          style: TextButton.styleFrom(
                            visualDensity: VisualDensity.compact,
                            tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                            padding: const EdgeInsets.symmetric(
                              horizontal: AppSpacing.s8,
                            ),
                            minimumSize: const Size(0, 28),
                          ),
                          child: const Text('Details'),
                        ),
                      IconButton(
                        tooltip: 'Dismiss demo data notice',
                        visualDensity: VisualDensity.compact,
                        constraints: const BoxConstraints.tightFor(
                          width: 32,
                          height: 32,
                        ),
                        padding: EdgeInsets.zero,
                        onPressed: () {
                          setState(() => _demoNoticeDismissed = true);
                        },
                        icon: const Icon(Icons.close_rounded, size: 16),
                      ),
                    ],
                  ),
                );
              },
            ),
          ],
          const SizedBox(height: AppDensity.sectionGap),
          _buildPortfolioSummary(snapshot),
          const SizedBox(height: AppDensity.sectionGap),
          _buildBrokerStatus(snapshot),
          const SizedBox(height: AppSpacing.s12),
          if (isWideDesktop)
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Expanded(
                  flex: 7,
                  child: _dashboardStack([
                    _buildRecommendationsSection(),
                    _buildPositionsSection(snapshot),
                    _buildActiveExecutionsSection(),
                  ]),
                ),
                const SizedBox(width: AppSpacing.s16),
                Expanded(
                  flex: 5,
                  child: _dashboardStack([
                    _buildMarketWatchlistSection(snapshot),
                    _buildPortfolioPerformanceSection(snapshot),
                    _buildRecentActivitySection(snapshot),
                  ]),
                ),
              ],
            )
          else
            _dashboardStack([
              _buildRecommendationsSection(),
              _buildMarketWatchlistSection(snapshot),
              _buildPositionsSection(snapshot),
              _buildActiveExecutionsSection(),
              _buildPortfolioPerformanceSection(snapshot),
              _buildRecentActivitySection(snapshot),
            ]),
        ],
      ),
    };
  }

  Widget _dashboardStack(List<Widget> sections) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (var index = 0; index < sections.length; index++) ...[
          if (index > 0) const SizedBox(height: AppDensity.sectionGap),
          sections[index],
        ],
      ],
    );
  }

  Widget _buildPortfolioSummary(UserDashboardSnapshot snapshot) {
    return PortfolioOverviewSection(
      summary: snapshot.summary,
      onOpenBrokerPortfolio: () => _openBrokerPortfolioScreen(snapshot),
    );
  }

  Widget _buildBrokerStatus(UserDashboardSnapshot snapshot) {
    return BrokerStatusCard(
      compactWhenConnected: true,
      onPortfolioChanged: _reloadBrokerData,
      brokerRepository: _brokerRepository,
      authLauncher: widget.authLauncher,
      onOpenBrokers: () => _selectNav(_navAccount),
      onOpenPortfolio: () => _openBrokerPortfolioScreen(snapshot),
    );
  }

  Widget _buildMarketWatchlistSection(UserDashboardSnapshot snapshot) {
    return ListenableBuilder(
      listenable: Listenable.merge(<Listenable>[
        _watchlistRepository,
        if (_marketRepository is Listenable) _marketRepository as Listenable,
      ]),
      builder: (context, _) {
        final useSharedWatchlist = _shouldUseSharedWatchlist(snapshot);
        return MarketWatchlistSection(
          marketIndices: snapshot.marketIndices,
          watchlist: _buildUnifiedWatchlist(snapshot),
          isWatchlistLoading:
              useSharedWatchlist && _watchlistRepository.isLoading,
          watchlistErrorMessage: useSharedWatchlist
              ? _watchlistRepository.errorMessage
              : null,
          onRetryWatchlist: useSharedWatchlist
              ? _watchlistRepository.load
              : null,
          maxWatchlistItems: 4,
          onViewAll: () => _selectNav(_navWatchlist),
          onOpenMarkets: () => _selectNav(_navMarkets),
          onSelectSymbol: _openInstrumentBySymbol,
        );
      },
    );
  }

  Widget _buildRecommendationsSection() {
    return ListenableBuilder(
      listenable: _decisionRepository,
      builder: (context, _) {
        return RecommendationsPreviewSection(
          recommendations: _recommendations,
          decisionRepository: _decisionRepository,
          maxItems:
              AppBreakpoints.getScreenType(MediaQuery.sizeOf(context).width) ==
                  AppScreenType.mobile
              ? 2
              : 5,
          onSelectRecommendation: _openRecommendationDetail,
          onViewAll: () => _selectNav(_navSuggestions),
          clock: widget.clock,
        );
      },
    );
  }

  Widget _buildActiveExecutionsSection() {
    return ListenableBuilder(
      listenable: _orderRepository,
      builder: (context, _) {
        return ActiveExecutionsSection(
          executions: _orderRepository.strategyExecutions,
          onViewMyTrades: () =>
              _openActivityOrders(ActivityWorkspaceTab.active),
        );
      },
    );
  }

  Widget _buildPositionsSection(UserDashboardSnapshot snapshot) {
    return ListenableBuilder(
      listenable: _brokerRepository,
      builder: (context, _) {
        return MyPositionsSection(
          positions: snapshot.positions,
          connectedBrokerCount: _brokerRepository.usableAccounts.length,
          onOpenBrokers: () => _selectNav(_navAccount),
          onOpenPortfolio: () => _openBrokerPortfolioScreen(snapshot),
        );
      },
    );
  }

  Widget _buildPortfolioPerformanceSection(UserDashboardSnapshot snapshot) {
    return PortfolioPerformanceSection(
      performanceByTimeframe: snapshot.performanceByTimeframe,
    );
  }

  Widget _buildRecentActivitySection(UserDashboardSnapshot snapshot) {
    return ListenableBuilder(
      listenable: Listenable.merge(<Listenable>[
        _decisionRepository,
        _orderRepository,
      ]),
      builder: (context, _) {
        return RecentActivitySection(
          activities: _buildMergedRecentActivity(snapshot),
          isLoading: _isRefreshing,
          maxItems: 5,
          onViewAll: () => _selectNav(_navMyTrades),
        );
      },
    );
  }
}

class _AllocationHoldingsTable extends StatelessWidget {
  const _AllocationHoldingsTable({required this.allocations});

  final List<AssetAllocationItem> allocations;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final table = AppDataTable<AssetAllocationItem>(
      columns: const <AppDataColumn>[
        AppDataColumn(label: 'Category', flex: 3),
        AppDataColumn(label: 'Holdings', numeric: true, flex: 1),
        AppDataColumn(label: 'Weight', numeric: true, flex: 1),
        AppDataColumn(label: 'Value (INR)', numeric: true, flex: 2),
      ],
      rows: allocations,
      cellBuilder: (context, item, rowIndex, columnIndex) {
        return switch (columnIndex) {
          0 => Text(
            item.categoryName,
            style: theme.textTheme.bodyMedium?.copyWith(
              color: palette.textPrimary,
              fontWeight: FontWeight.w500,
            ),
          ),
          1 => Text(
            '${item.holdingsCount}',
            style: AppTypography.financialNumber(
              fontSize: 14,
              fontWeight: FontWeight.w500,
              color: palette.textSecondary,
            ),
          ),
          2 => Text(
            '${item.percentage.toStringAsFixed(1)}%',
            style: AppTypography.financialNumber(
              fontSize: 14,
              fontWeight: FontWeight.w600,
              color: palette.textPrimary,
            ),
          ),
          _ => Text(
            InrFormatter.format(item.amount),
            style: AppTypography.financialNumber(
              fontSize: 14,
              fontWeight: FontWeight.w600,
              color: palette.textPrimary,
            ),
          ),
        };
      },
    );

    return AppCard(
      header: AppSectionHeader(
        title: 'Category Summary',
        subtitle: 'Asset class weights and INR valuation',
      ),
      child: LayoutBuilder(
        builder: (context, constraints) {
          const minTableWidth = 480.0;
          if (constraints.maxWidth >= minTableWidth) {
            return table;
          }
          return SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: SizedBox(width: minTableWidth, child: table),
          );
        },
      ),
    );
  }
}
