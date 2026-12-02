import 'package:material_ui/material_ui.dart';

import '../../../../core/authentication/auth_service.dart';
import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../../account/data/broker_repository.dart';
import '../../account/screens/account_workspace.dart';
import '../../account/screens/subscription_screen.dart';
import '../../account/widgets/subscription_entry_section.dart';
import '../../markets/data/market_repository.dart';
import '../../markets/models/market_models.dart';
import '../../markets/screens/instrument_detail_screen.dart';
import '../../markets/screens/markets_workspace.dart';
import '../../portfolio/data/broker_portfolio_repository.dart';
import '../../portfolio/widgets/broker_portfolio_workspace.dart';
import '../../recommendations/data/recommendation_repository.dart';
import '../../recommendations/models/recommendation_models.dart';
import '../../recommendations/screens/recommendation_detail_screen.dart';
import '../../recommendations/screens/recommendations_screen.dart';
import '../../recommendations/widgets/recommendations_preview_section.dart';
import '../../shared/broker_boundary.dart';
import '../../trading/data/order_repository.dart';
import '../../trading/models/trading_models.dart';
import '../../trading/screens/orders_and_activity_workspace.dart';
import '../../trading/screens/trade_workspace.dart';
import '../../watchlist/data/watchlist_repository.dart';
import '../../watchlist/screens/watchlist_workspace.dart';
import '../data/mock_user_dashboard_repository.dart';
import '../models/user_dashboard_models.dart';
import '../utils/inr_formatter.dart';
import 'asset_allocation_section.dart';
import 'dashboard_header.dart';
import 'market_watchlist_section.dart';
import 'portfolio_overview_section.dart';
import 'portfolio_performance_section.dart';
import 'recent_activity_section.dart';

/// Shared, authentication-agnostic presentation shell for the User App.
///
/// Hosts the User App workspaces (Dashboard, Allocation, Markets, Watchlist,
/// Trade, Activity, Account) and is reused by both the authenticated production
/// [UserHomeScreen] and the development-only preview entry point.
class UserDashboardScaffold extends StatefulWidget {
  const UserDashboardScaffold({
    super.key,
    required this.profile,
    required this.environmentLabel,
    this.repository,
    this.marketRepository,
    this.watchlistRepository,
    this.orderRepository,
    this.recommendationRepository,
    this.brokerGateway,
    this.brokerRepository,
    this.portfolioRepository,
    this.authService,
    this.clock,
    this.appBarActions,
    this.topBanner,
    this.sidebarFooterLabel = 'Demo Portfolio Mode',
  });

  final UserDisplayProfile profile;
  final String environmentLabel;
  final UserDashboardRepository? repository;
  final MarketRepository? marketRepository;
  final WatchlistRepository? watchlistRepository;
  final OrderRepository? orderRepository;
  final RecommendationRepository? recommendationRepository;
  final BrokerGateway? brokerGateway;
  final BrokerConnectionRepository? brokerRepository;
  final BrokerPortfolioRepository? portfolioRepository;
  final AuthService? authService;
  final DateTime Function()? clock;
  final List<Widget>? appBarActions;
  final Widget? topBanner;
  final String sidebarFooterLabel;

  @override
  State<UserDashboardScaffold> createState() => _UserDashboardScaffoldState();
}

class _UserDashboardScaffoldState extends State<UserDashboardScaffold> {
  static const String _navDashboard = 'dashboard';
  static const String _navAllocation = 'allocation';
  static const String _navMarkets = 'markets';
  static const String _navWatchlist = 'watchlist';
  static const String _navTrade = 'trade';
  static const String _navActivity = 'activity';
  static const String _navAccount = 'account';

  static const List<AppNavItem> _navItems = <AppNavItem>[
    AppNavItem(
      id: _navDashboard,
      label: 'Dashboard',
      icon: Icons.dashboard_outlined,
      activeIcon: Icons.dashboard_rounded,
    ),
    AppNavItem(
      id: _navAllocation,
      label: 'Allocation',
      icon: Icons.pie_chart_outline_rounded,
      activeIcon: Icons.pie_chart_rounded,
    ),
    AppNavItem(
      id: _navMarkets,
      label: 'Markets',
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
      id: _navTrade,
      label: 'Trade',
      icon: Icons.swap_horiz_rounded,
      activeIcon: Icons.swap_horiz_rounded,
    ),
    AppNavItem(
      id: _navActivity,
      label: 'Activity',
      icon: Icons.receipt_long_outlined,
      activeIcon: Icons.receipt_long_rounded,
    ),
    AppNavItem(
      id: _navAccount,
      label: 'Account',
      icon: Icons.manage_accounts_outlined,
      activeIcon: Icons.manage_accounts_rounded,
    ),
  ];

  static const List<String> _mobilePrimaryNavIds = <String>[
    _navDashboard,
    _navMarkets,
    _navWatchlist,
    _navTrade,
  ];

  late UserDashboardRepository _repository;
  late MarketRepository _marketRepository;
  late WatchlistRepository _watchlistRepository;
  late OrderRepository _orderRepository;
  late RecommendationRepository _recommendationRepository;
  late BrokerGateway _brokerGateway;
  late BrokerConnectionRepository _brokerRepository;
  late BrokerPortfolioRepository _portfolioRepository;

  bool _ownsWatchlistRepository = false;
  bool _ownsOrderRepository = false;
  bool _ownsBrokerRepository = false;

  UserDashboardSnapshot? _snapshot;
  late List<WiseRecommendation> _recommendations;
  Object? _loadError;
  bool _isInitialLoading = false;
  bool _isRefreshing = false;
  bool _showDemoNotice = true;
  String _selectedNavId = _navDashboard;
  UserDisplayProfile? _localProfileDraft;

  TradeModeTab _tradeTab = TradeModeTab.equity;
  MarketInstrument? _tradeInstrument;
  TradeSide _tradeSide = TradeSide.buy;
  WiseRecommendation? _tradeRecommendation;
  ActivityWorkspaceTab _activityTab = ActivityWorkspaceTab.all;

  @override
  void initState() {
    super.initState();
    _repository = widget.repository ?? const MockUserDashboardRepository();
    _marketRepository = widget.marketRepository ?? const MockMarketRepository();
    if (widget.watchlistRepository != null) {
      _watchlistRepository = widget.watchlistRepository!;
      _ownsWatchlistRepository = false;
    } else {
      _watchlistRepository = LocalWatchlistRepository(clock: widget.clock);
      _ownsWatchlistRepository = true;
    }
    if (widget.orderRepository != null) {
      _orderRepository = widget.orderRepository!;
      _ownsOrderRepository = false;
    } else {
      _orderRepository = MockOrderRepository(clock: widget.clock);
      _ownsOrderRepository = true;
    }
    _recommendationRepository =
        widget.recommendationRepository ?? const MockRecommendationRepository();
    _brokerGateway = widget.brokerGateway ?? const SimulatedBrokerGateway();
    if (widget.brokerRepository != null) {
      _brokerRepository = widget.brokerRepository!;
      _ownsBrokerRepository = false;
    } else {
      _brokerRepository = MockBrokerRepository(clock: widget.clock);
      _ownsBrokerRepository = true;
    }
    _portfolioRepository =
        widget.portfolioRepository ??
        MockBrokerPortfolioRepository(clock: widget.clock);

    _recommendations = _recommendationRepository.getInitialRecommendations();
    _watchlistRepository.load();

    _snapshot = _repository.getInitialSnapshot();
    if (_snapshot == null) {
      _loadInitialDashboard();
    }
  }

  @override
  void didUpdateWidget(covariant UserDashboardScaffold oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.profile != oldWidget.profile) {
      _localProfileDraft = null;
    }
    if (widget.repository != oldWidget.repository) {
      _repository = widget.repository ?? const MockUserDashboardRepository();
      _snapshot = _repository.getInitialSnapshot();
      _loadError = null;
      if (_snapshot == null) {
        _loadInitialDashboard();
      }
    }
    if (widget.marketRepository != oldWidget.marketRepository) {
      _marketRepository =
          widget.marketRepository ?? const MockMarketRepository();
    }
    if (widget.watchlistRepository != oldWidget.watchlistRepository) {
      if (_ownsWatchlistRepository) {
        _watchlistRepository.dispose();
      }
      if (widget.watchlistRepository != null) {
        _watchlistRepository = widget.watchlistRepository!;
        _ownsWatchlistRepository = false;
      } else {
        _watchlistRepository = LocalWatchlistRepository(clock: widget.clock);
        _ownsWatchlistRepository = true;
      }
      _watchlistRepository.load();
    }
    if (widget.orderRepository != oldWidget.orderRepository) {
      if (_ownsOrderRepository) {
        _orderRepository.dispose();
      }
      if (widget.orderRepository != null) {
        _orderRepository = widget.orderRepository!;
        _ownsOrderRepository = false;
      } else {
        _orderRepository = MockOrderRepository(clock: widget.clock);
        _ownsOrderRepository = true;
      }
    }
    if (widget.recommendationRepository != oldWidget.recommendationRepository) {
      _recommendationRepository =
          widget.recommendationRepository ??
          const MockRecommendationRepository();
      _recommendations = _recommendationRepository.getInitialRecommendations();
    }
    if (widget.brokerGateway != oldWidget.brokerGateway) {
      _brokerGateway = widget.brokerGateway ?? const SimulatedBrokerGateway();
    }
    if (widget.brokerRepository != oldWidget.brokerRepository) {
      if (_ownsBrokerRepository) {
        _brokerRepository.dispose();
      }
      if (widget.brokerRepository != null) {
        _brokerRepository = widget.brokerRepository!;
        _ownsBrokerRepository = false;
      } else {
        _brokerRepository = MockBrokerRepository(clock: widget.clock);
        _ownsBrokerRepository = true;
      }
    }
    if (widget.portfolioRepository != oldWidget.portfolioRepository) {
      _portfolioRepository =
          widget.portfolioRepository ??
          MockBrokerPortfolioRepository(clock: widget.clock);
    }
  }

  @override
  void dispose() {
    if (_ownsWatchlistRepository) {
      _watchlistRepository.dispose();
    }
    if (_ownsOrderRepository) {
      _orderRepository.dispose();
    }
    if (_ownsBrokerRepository) {
      _brokerRepository.dispose();
    }
    super.dispose();
  }

  Future<void> _loadInitialDashboard() async {
    setState(() {
      _isInitialLoading = true;
      _loadError = null;
    });
    try {
      final snapshot = await _repository.fetchDashboard();
      if (!mounted) return;
      setState(() {
        _snapshot = snapshot;
        _isInitialLoading = false;
      });
    } catch (error) {
      if (!mounted) return;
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
      final snapshot = await _repository.fetchDashboard();
      if (!mounted) return;
      setState(() {
        _snapshot = snapshot;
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

  void _selectNav(String navId) {
    setState(() {
      _selectedNavId = navId;
      if (navId == _navActivity) {
        _activityTab = ActivityWorkspaceTab.all;
      }
    });
  }

  void _openInstrumentDetail(MarketInstrument instrument) {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (context) => InstrumentDetailScreen(
          instrument: instrument,
          marketRepository: _marketRepository,
          watchlistRepository: _watchlistRepository,
          recommendationRepository: _recommendationRepository,
          onSelectRecommendation: _openRecommendationDetail,
          onStartTrade: (inst, side) => _startEquityTrade(inst, side),
        ),
      ),
    );
  }

  void _openRecommendationDetail(WiseRecommendation recommendation) {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (context) => RecommendationDetailScreen(
          recommendation: recommendation,
          onLoadIntoTrade: _loadRecommendationIntoTrade,
        ),
      ),
    );
  }

  void _openRecommendationsScreen() {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (context) => RecommendationsScreen(
          recommendationRepository: _recommendationRepository,
          onLoadIntoTrade: _loadRecommendationIntoTrade,
        ),
      ),
    );
  }

  void _openSubscriptionScreen() {
    Navigator.of(
      context,
    ).push(MaterialPageRoute<void>(builder: (_) => const SubscriptionScreen()));
  }

  void _openInstrumentBySymbol(String symbol) {
    final inst = _marketRepository.findBySymbol(symbol);
    if (inst != null) {
      _openInstrumentDetail(inst);
    }
  }

  void _startEquityTrade(MarketInstrument instrument, TradeSide side) {
    setState(() {
      _selectedNavId = _navTrade;
      _tradeTab = TradeModeTab.equity;
      _tradeInstrument = instrument;
      _tradeSide = side;
      _tradeRecommendation = null;
    });
  }

  void _loadRecommendationIntoTrade(WiseRecommendation recommendation) {
    if (recommendation.isMultiLegStrategy) {
      setState(() {
        _selectedNavId = _navTrade;
        _tradeTab = TradeModeTab.strategy;
        _tradeRecommendation = recommendation;
      });
      return;
    }

    final inst =
        _marketRepository.findBySymbol(recommendation.underlyingSymbol) ??
        _marketRepository.getAllInstruments().firstWhere(
          (i) => i.category != InstrumentCategory.marketIndex,
        );
    final side =
        recommendation.legs.isNotEmpty &&
            recommendation.legs.first.transactionType == 'SELL'
        ? TradeSide.sell
        : TradeSide.buy;

    setState(() {
      _selectedNavId = _navTrade;
      _tradeTab = TradeModeTab.equity;
      _tradeInstrument = inst;
      _tradeSide = side;
      _tradeRecommendation = null;
    });
  }

  void _openActivityOrders(ActivityWorkspaceTab tab) {
    setState(() {
      _selectedNavId = _navActivity;
      _activityTab = tab;
    });
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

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
      actions: widget.appBarActions,
    );

    final navHeader = Padding(
      padding: const EdgeInsets.all(AppSpacing.s16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(
            'Portfolio Workspace',
            style: theme.textTheme.labelLarge?.copyWith(
              color: palette.textPrimary,
            ),
          ),
          const SizedBox(height: 2),
          Text(
            'Environment: ${widget.environmentLabel}',
            style: theme.textTheme.labelSmall?.copyWith(
              color: palette.textSecondary,
            ),
          ),
        ],
      ),
    );

    final navFooter = Padding(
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
              widget.sidebarFooterLabel,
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
    final now = (widget.clock ?? DateTime.now)();

    if (_isInitialLoading && _snapshot == null) {
      return const Center(
        child: AppLoadingIndicator(message: 'Loading investment dashboard...'),
      );
    }

    if (_loadError != null && _snapshot == null) {
      return Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 480),
          child: AppErrorState(
            title: 'Unable to Load Dashboard',
            description: 'We could not prepare your portfolio summary right now. Please try again.',
            onRetry: _loadInitialDashboard,
          ),
        ),
      );
    }

    final snapshot = _snapshot;
    if (snapshot == null) {
      return const SizedBox.shrink();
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
            ? AppSpacing.s16
            : AppSpacing.s24;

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
                      ListenableBuilder(
                        listenable: _brokerRepository,
                        builder: (context, _) {
                          return DashboardHeader(
                            profile: _localProfileDraft ?? widget.profile,
                            now: now,
                            environmentLabel: widget.environmentLabel,
                            isRefreshing: _isRefreshing,
                            onRefresh: _refreshDashboard,
                            connectedBrokerCount:
                                _brokerRepository.usableAccounts.length,
                            onOpenAccount: () => _selectNav(_navAccount),
                          );
                        },
                      ),
                      if (_showDemoNotice) ...[
                        const SizedBox(height: AppSpacing.s16),
                        AppFeedbackBanner(
                          title: 'Demonstration Mode',
                          message: snapshot.dataNotice,
                          variant: AppFeedbackVariant.info,
                          onDismiss: () {
                            setState(() => _showDemoNotice = false);
                          },
                        ),
                      ],
                      if (_loadError != null) ...[
                        const SizedBox(height: AppSpacing.s16),
                        AppFeedbackBanner(
                          title: 'Refresh Failed',
                          message: 'Could not refresh dashboard figures. Showing last available demo snapshot.',
                          variant: AppFeedbackVariant.warning,
                          action: AppButton(
                            text: 'Retry',
                            variant: AppButtonVariant.outlined,
                            size: AppButtonSize.small,
                            onPressed: _refreshDashboard,
                          ),
                        ),
                      ],
                      const SizedBox(height: AppSpacing.s24),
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

    return switch (_selectedNavId) {
      _navAllocation => Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          BrokerPortfolioWorkspace(
            brokerRepository: _brokerRepository,
            portfolioRepository: _portfolioRepository,
          ),
          const SizedBox(height: AppSpacing.s24),
          PortfolioOverviewSection(summary: snapshot.summary),
          const SizedBox(height: AppSpacing.s24),
          AssetAllocationSection(allocations: snapshot.allocations),
          const SizedBox(height: AppSpacing.s24),
          _AllocationHoldingsTable(allocations: snapshot.allocations),
        ],
      ),
      _navMarkets => MarketsWorkspace(
        marketRepository: _marketRepository,
        watchlistRepository: _watchlistRepository,
        onOpenInstrument: _openInstrumentDetail,
        onStartTrade: _startEquityTrade,
      ),
      _navWatchlist => WatchlistWorkspace(
        watchlistRepository: _watchlistRepository,
        marketRepository: _marketRepository,
        onOpenInstrument: _openInstrumentDetail,
        onOpenMarkets: () => _selectNav(_navMarkets),
        onStartTrade: _startEquityTrade,
      ),
      _navTrade => TradeWorkspace(
        marketRepository: _marketRepository,
        orderRepository: _orderRepository,
        recommendationRepository: _recommendationRepository,
        brokerGateway: _brokerGateway,
        brokerRepository: _brokerRepository,
        onSelectRecommendation: _openRecommendationDetail,
        initialTab: _tradeTab,
        initialInstrument: _tradeInstrument,
        initialSide: _tradeSide,
        initialRecommendation: _tradeRecommendation,
        onViewOrders: () => _openActivityOrders(ActivityWorkspaceTab.orders),
        onViewStrategyOrders: () =>
            _openActivityOrders(ActivityWorkspaceTab.strategies),
      ),
      _navActivity => OrdersAndActivityWorkspace(
        orderRepository: _orderRepository,
        initialTab: _activityTab,
        clock: widget.clock,
      ),
      _navAccount => AccountWorkspace(
        profile: _localProfileDraft ?? widget.profile,
        environmentLabel: widget.environmentLabel,
        brokerRepository: _brokerRepository,
        authService: widget.authService,
        hasLocalProfileDraft: _localProfileDraft != null,
        onProfileDraftSaved: (updated) {
          setState(() => _localProfileDraft = updated);
        },
        onProfileDraftReset: () {
          setState(() => _localProfileDraft = null);
        },
      ),
      _ => Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          PortfolioOverviewSection(summary: snapshot.summary),
          const SizedBox(height: AppSpacing.s24),
          if (isWideDesktop)
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Expanded(
                  flex: 7,
                  child: PortfolioPerformanceSection(
                    performanceByTimeframe: snapshot.performanceByTimeframe,
                  ),
                ),
                const SizedBox(width: AppSpacing.s16),
                Expanded(
                  flex: 5,
                  child: AssetAllocationSection(
                    allocations: snapshot.allocations,
                    onViewDetails: () => _selectNav(_navAllocation),
                  ),
                ),
              ],
            )
          else ...[
            PortfolioPerformanceSection(
              performanceByTimeframe: snapshot.performanceByTimeframe,
            ),
            const SizedBox(height: AppSpacing.s24),
            AssetAllocationSection(
              allocations: snapshot.allocations,
              onViewDetails: () => _selectNav(_navAllocation),
            ),
          ],
          const SizedBox(height: AppSpacing.s24),
          if (isWideDesktop)
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Expanded(
                  child: MarketWatchlistSection(
                    marketIndices: snapshot.marketIndices,
                    watchlist: snapshot.watchlist,
                    maxWatchlistItems: 4,
                    onViewAll: () => _selectNav(_navWatchlist),
                    onOpenMarkets: () => _selectNav(_navMarkets),
                    onSelectSymbol: _openInstrumentBySymbol,
                  ),
                ),
                const SizedBox(width: AppSpacing.s16),
                Expanded(
                  child: RecentActivitySection(
                    activities: snapshot.recentActivity,
                    isLoading: _isRefreshing,
                    maxItems: 5,
                    onViewAll: () => _selectNav(_navActivity),
                  ),
                ),
              ],
            )
          else ...[
            MarketWatchlistSection(
              marketIndices: snapshot.marketIndices,
              watchlist: snapshot.watchlist,
              maxWatchlistItems: 4,
              onViewAll: () => _selectNav(_navWatchlist),
              onOpenMarkets: () => _selectNav(_navMarkets),
              onSelectSymbol: _openInstrumentBySymbol,
            ),
            const SizedBox(height: AppSpacing.s24),
            RecentActivitySection(
              activities: snapshot.recentActivity,
              isLoading: _isRefreshing,
              maxItems: 5,
              onViewAll: () => _selectNav(_navActivity),
            ),
          ],
          const SizedBox(height: AppSpacing.s24),
          RecommendationsPreviewSection(
            recommendations: _recommendations,
            onSelectRecommendation: _openRecommendationDetail,
            onViewAll: _openRecommendationsScreen,
          ),
          const SizedBox(height: AppSpacing.s24),
          SubscriptionEntrySection(
            compact: true,
            onOpenSubscription: _openSubscriptionScreen,
          ),
        ],
      ),
    };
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
      header: const AppSectionHeader(
        title: 'Category Summary',
        subtitle: 'Asset class weights and INR valuation (Demo Data)',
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
