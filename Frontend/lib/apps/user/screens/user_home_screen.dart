import 'package:material_ui/material_ui.dart';

import '../../../core/authentication/auth_service.dart';
import '../../../core/authentication/auth_session.dart';
import '../../../shared/components/components.dart';
import '../../../shared/themes/app_colors.dart';
import '../../../shared/themes/app_spacing.dart';
import '../../../shared/themes/app_typography.dart';
import '../dashboard/data/mock_user_dashboard_repository.dart';
import '../dashboard/models/user_dashboard_models.dart';
import '../dashboard/utils/inr_formatter.dart';
import '../dashboard/widgets/asset_allocation_section.dart';
import '../dashboard/widgets/dashboard_header.dart';
import '../dashboard/widgets/market_watchlist_section.dart';
import '../dashboard/widgets/portfolio_overview_section.dart';
import '../dashboard/widgets/portfolio_performance_section.dart';
import '../dashboard/widgets/recent_activity_section.dart';

/// Authenticated User Dashboard & Investment Summary screen.
class UserHomeScreen extends StatefulWidget {
  const UserHomeScreen({
    super.key,
    required this.environmentLabel,
    this.authService,
    this.repository,
    this.clock,
  });

  final String environmentLabel;
  final AuthService? authService;
  final UserDashboardRepository? repository;
  final DateTime Function()? clock;

  @override
  State<UserHomeScreen> createState() => _UserHomeScreenState();
}

class _UserHomeScreenState extends State<UserHomeScreen> {
  static const String _navDashboard = 'dashboard';
  static const String _navAllocation = 'allocation';
  static const String _navWatchlist = 'watchlist';
  static const String _navActivity = 'activity';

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
      id: _navWatchlist,
      label: 'Watchlist',
      icon: Icons.show_chart_rounded,
    ),
    AppNavItem(
      id: _navActivity,
      label: 'Activity',
      icon: Icons.receipt_long_outlined,
      activeIcon: Icons.receipt_long_rounded,
    ),
  ];

  late UserDashboardRepository _repository;
  UserDashboardSnapshot? _snapshot;
  Object? _loadError;
  bool _isInitialLoading = false;
  bool _isRefreshing = false;
  bool _showDemoNotice = true;
  String _selectedNavId = _navDashboard;

  @override
  void initState() {
    super.initState();
    _repository = widget.repository ?? const MockUserDashboardRepository();
    _snapshot = _repository.getInitialSnapshot();
    if (_snapshot == null) {
      _loadInitialDashboard();
    }
  }

  @override
  void didUpdateWidget(covariant UserHomeScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.repository != oldWidget.repository) {
      _repository = widget.repository ?? const MockUserDashboardRepository();
      _snapshot = _repository.getInitialSnapshot();
      _loadError = null;
      if (_snapshot == null) {
        _loadInitialDashboard();
      }
    }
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
    if (_selectedNavId == navId) return;
    setState(() {
      _selectedNavId = navId;
    });
  }

  @override
  Widget build(BuildContext context) {
    final auth = widget.authService;
    if (auth == null) {
      return _buildShell(context, session: null);
    }

    return ListenableBuilder(
      listenable: auth,
      builder: (context, _) => _buildShell(context, session: auth.session),
    );
  }

  Widget _buildShell(BuildContext context, {required AuthSession? session}) {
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
      actions: widget.authService == null
          ? null
          : <Widget>[
              Padding(
                padding: const EdgeInsets.only(right: AppSpacing.s8),
                child: Semantics(
                  button: true,
                  label: 'Sign out of the User app',
                  child: TextButton.icon(
                    onPressed: () => widget.authService!.logout(),
                    icon: const Icon(Icons.logout_outlined, size: 18),
                    label: const Text('Sign out'),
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
              'Demo Portfolio Mode',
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
          header: isDesktop ? navHeader : null,
          footer: isDesktop ? navFooter : null,
          body: _buildBody(context, session: session),
        );
      },
    );
  }

  Widget _buildBody(BuildContext context, {required AuthSession? session}) {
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
                      DashboardHeader(
                        session: session,
                        now: now,
                        environmentLabel: widget.environmentLabel,
                        isRefreshing: _isRefreshing,
                        onRefresh: _refreshDashboard,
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
          PortfolioOverviewSection(summary: snapshot.summary),
          const SizedBox(height: AppSpacing.s24),
          AssetAllocationSection(allocations: snapshot.allocations),
          const SizedBox(height: AppSpacing.s24),
          _AllocationHoldingsTable(allocations: snapshot.allocations),
        ],
      ),
      _navWatchlist => Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          MarketWatchlistSection(
            marketIndices: snapshot.marketIndices,
            watchlist: snapshot.watchlist,
            maxWatchlistItems: null,
          ),
        ],
      ),
      _navActivity => Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          RecentActivitySection(
            activities: snapshot.recentActivity,
            isLoading: _isRefreshing,
            maxItems: null,
          ),
        ],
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
            ),
            const SizedBox(height: AppSpacing.s24),
            RecentActivitySection(
              activities: snapshot.recentActivity,
              isLoading: _isRefreshing,
              maxItems: 5,
              onViewAll: () => _selectNav(_navActivity),
            ),
          ],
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
