import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../account/screens/broker_connections_screen.dart';
import '../../shared/api_parsing.dart';
import '../../shared/broker_boundary.dart';
import '../../trading/widgets/broker_account_selector.dart';
import '../data/api_broker_portfolio_repository.dart';
import '../data/broker_portfolio_repository.dart';
import '../models/broker_portfolio_models.dart';
import 'broker_funds_summary_card.dart';
import 'broker_holdings_section.dart';
import 'broker_positions_section.dart';

enum PortfolioSectionTab {
  all('All'),
  holdings('Holdings'),
  positions('Positions'),
  funds('Funds & Margin');

  const PortfolioSectionTab(this.label);

  final String label;
}

/// Account-scoped Broker Holdings, Positions, and Funds workspace hosted inside
/// the Allocation & Portfolio area of the User App.
///
/// Reuses [BrokerConnectionRepository] and [BrokerAccountSelectionHelper] so:
/// - 0 usable accounts show an optional empty state with a route to
///   [BrokerConnectionsScreen] and display zero fake holdings/funds.
/// - 1 usable account preselects that account automatically.
/// - 2+ usable accounts require explicit selection and never silently switch.
class BrokerPortfolioWorkspace extends StatefulWidget {
  const BrokerPortfolioWorkspace({
    super.key,
    required this.brokerRepository,
    required this.portfolioRepository,
    this.initialTab = PortfolioSectionTab.all,
    this.onOpenBrokerConnections,
    this.onOpenAccount,
  });

  final BrokerConnectionRepository brokerRepository;
  final BrokerPortfolioRepository portfolioRepository;
  final PortfolioSectionTab initialTab;
  final VoidCallback? onOpenBrokerConnections;
  final VoidCallback? onOpenAccount;

  @override
  State<BrokerPortfolioWorkspace> createState() =>
      _BrokerPortfolioWorkspaceState();
}

class _BrokerPortfolioWorkspaceState extends State<BrokerPortfolioWorkspace> {
  late PortfolioSectionTab _activeTab;
  String? _selectedAccountId;
  bool _hasExplicitSelection = false;
  bool _showClearedNotice = false;

  BrokerAccountPortfolioSnapshot? _snapshot;
  bool _isLoading = false;
  String? _errorMessage;

  @override
  void initState() {
    super.initState();
    _activeTab = widget.initialTab;
    widget.brokerRepository.addListener(_onBrokerRepositoryChanged);
    _syncSelectionAndLoad(notifyState: false);
  }

  @override
  void didUpdateWidget(covariant BrokerPortfolioWorkspace oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.brokerRepository != oldWidget.brokerRepository) {
      oldWidget.brokerRepository.removeListener(_onBrokerRepositoryChanged);
      widget.brokerRepository.addListener(_onBrokerRepositoryChanged);
      _syncSelectionAndLoad(notifyState: false);
    } else if (widget.portfolioRepository != oldWidget.portfolioRepository) {
      _syncSelectionAndLoad(notifyState: false);
    }
    if (widget.initialTab != oldWidget.initialTab) {
      _activeTab = widget.initialTab;
    }
  }

  @override
  void dispose() {
    widget.brokerRepository.removeListener(_onBrokerRepositoryChanged);
    super.dispose();
  }

  void _onBrokerRepositoryChanged() {
    if (!mounted) return;
    _syncSelectionAndLoad(notifyState: true);
  }

  BrokerSelectionState _computeSelectionState() {
    return BrokerAccountSelectionHelper.reconcile(
      allAccounts: widget.brokerRepository.accounts,
      currentSelectedId: _selectedAccountId,
      hasExplicitSelection: _hasExplicitSelection,
    );
  }

  void _syncSelectionAndLoad({required bool notifyState}) {
    final next = _computeSelectionState();
    final previousId = _selectedAccountId;
    _selectedAccountId = next.selectedAccountId;
    _hasExplicitSelection = next.hasExplicitSelection;
    if (next.selectionClearedNotice) {
      _showClearedNotice = true;
    } else if (next.selectedAccount != null || next.hasNoUsableAccounts) {
      _showClearedNotice = false;
    }

    final account = next.selectedAccount;
    if (account == null) {
      _snapshot = null;
      _isLoading = false;
      _errorMessage = null;
    } else if (account.id != previousId || _snapshot == null) {
      _loadForAccount(account, notifyLoading: notifyState);
    }

    if (notifyState && mounted) {
      setState(() {});
    }
  }

  void _loadForAccount(
    ConnectedBrokerAccount account, {
    bool notifyLoading = true,
  }) {
    final immediate = widget.portfolioRepository.getSnapshotForAccount(account);
    if (immediate != null) {
      _snapshot = immediate;
      _isLoading = false;
      _errorMessage = null;
      return;
    }
    _fetchAccountPortfolio(account, notifyLoading: notifyLoading);
  }

  Future<void> _fetchAccountPortfolio(
    ConnectedBrokerAccount account, {
    bool notifyLoading = true,
    bool triggerBackendSync = false,
  }) async {
    if (notifyLoading && mounted) {
      setState(() {
        _isLoading = true;
        _errorMessage = null;
      });
    } else {
      _isLoading = true;
      _errorMessage = null;
    }

    try {
      final repo = widget.portfolioRepository;
      final fetched = triggerBackendSync && repo is ApiBrokerPortfolioRepository
          ? await repo.syncPortfolioForAccount(account)
          : await repo.fetchPortfolioForAccount(account);
      if (!mounted || _selectedAccountId != account.id) return;
      setState(() {
        _snapshot = fetched;
        _isLoading = false;
        _errorMessage = null;
      });
    } catch (error) {
      if (!mounted || _selectedAccountId != account.id) return;
      setState(() {
        _isLoading = false;
        _errorMessage = ApiParsing.friendlyError(
          error,
          fallback: 'Unable to load broker portfolio.',
        );
      });
    }
  }

  Future<void> _openBrokerConnections() async {
    final handler = widget.onOpenAccount ?? widget.onOpenBrokerConnections;
    if (handler != null) {
      handler();
      return;
    }
    await Navigator.of(context).push<void>(
      MaterialPageRoute<void>(
        builder: (_) =>
            BrokerConnectionsScreen(brokerRepository: widget.brokerRepository),
      ),
    );
    if (!mounted) return;
    _syncSelectionAndLoad(notifyState: true);
  }

  void _handleExplicitSelection(String? accountId) {
    setState(() {
      _selectedAccountId = accountId;
      _hasExplicitSelection = accountId != null;
      _showClearedNotice = false;
      _errorMessage = null;
      _snapshot = null;
    });
    final state = _computeSelectionState();
    final selected = state.selectedAccount;
    if (selected != null) {
      _loadForAccount(selected, notifyLoading: true);
      setState(() {});
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final selectionState = _computeSelectionState();
    final selectedAccount = selectionState.selectedAccount;
    final isSimulated =
        _snapshot?.isSimulated ?? widget.brokerRepository.isSimulatedMode;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (isSimulated) ...[
          const AppFeedbackBanner(
            title: 'Simulated portfolio data',
            message: 'Values are sample figures and are not connected to a live broker account.',
            variant: AppFeedbackVariant.info,
          ),
          const SizedBox(height: AppSpacing.s16),
        ],
        AppCard(
          header: AppSectionHeader(
            title: 'Broker Holdings, Positions & Funds',
            subtitle: selectedAccount != null
                ? 'Active Account: ${selectedAccount.displayLabel}'
                : 'Account-scoped portfolio view (optional broker linking)',
            trailing: selectedAccount != null
                ? AppButton(
                    text: isSimulated ? 'Refresh Portfolio' : 'Sync Portfolio',
                    variant: AppButtonVariant.outlined,
                    size: AppButtonSize.small,
                    icon: const Icon(Icons.refresh_rounded),
                    enabled: !_isLoading,
                    onPressed: () => _fetchAccountPortfolio(
                      selectedAccount,
                      triggerBackendSync: !isSimulated,
                    ),
                  )
                : null,
          ),
          child: BrokerAccountSelectorCard(
            selectionState: selectionState,
            showClearedNotice: _showClearedNotice,
            headerLabel: 'Portfolio Broker Account',
            noAccountsMessage: isSimulated
                ? 'Connect a simulated broker account to inspect account-specific Holdings, Positions, and Funds. You can still browse Asset Allocation, Markets, Watchlist, and Recommendations without connecting a broker.'
                : 'Connect a supported broker account to inspect account-specific Holdings, Positions, and Funds. You can still browse Dashboard, Markets, Watchlist, and Recommendations without connecting a broker.',
            reconnectMessage: 'Your connected broker session requires reconnection before viewing or syncing broker-specific holdings, positions, and funds.',
            multipleBannerMessage: 'Multiple connected broker accounts are active. Choose which account\'s holdings, positions, and funds to display.',
            dropdownHintText: 'Choose a broker account to view portfolio',
            dropdownHelperText: 'All holdings, positions, and funds belong strictly to the selected account',
            onAccountSelected: _handleExplicitSelection,
            onConnectOrManageBroker: _openBrokerConnections,
          ),
        ),
        if (selectedAccount != null) ...[
          const SizedBox(height: AppSpacing.s16),
          Wrap(
            spacing: AppSpacing.s8,
            runSpacing: AppSpacing.s8,
            children: [
              for (final tab in PortfolioSectionTab.values)
                Semantics(
                  button: true,
                  selected: _activeTab == tab,
                  label: 'Show ${tab.label}',
                  child: Material(
                    color: _activeTab == tab
                        ? palette.interactiveContainer
                        : palette.surface,
                    shape: RoundedRectangleBorder(
                      borderRadius: AppRadius.mediumAll,
                      side: BorderSide(
                        color: _activeTab == tab
                            ? palette.interactivePrimary
                            : palette.border,
                      ),
                    ),
                    clipBehavior: Clip.antiAlias,
                    child: InkWell(
                      onTap: () => setState(() => _activeTab = tab),
                      child: Padding(
                        padding: const EdgeInsets.symmetric(
                          horizontal: AppSpacing.s16,
                          vertical: AppSpacing.s12,
                        ),
                        child: Text(
                          tab.label,
                          style: theme.textTheme.labelLarge?.copyWith(
                            color: _activeTab == tab
                                ? palette.onInteractiveContainer
                                : palette.textSecondary,
                            fontWeight: _activeTab == tab
                                ? FontWeight.w700
                                : FontWeight.w500,
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
            ],
          ),
          const SizedBox(height: AppSpacing.s16),
          if (_isLoading && _snapshot == null)
            Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                AppCardSkeleton(
                  height: 96,
                  message: isSimulated
                      ? 'Loading simulated broker holdings, positions, and funds...'
                      : 'Loading broker holdings, positions, and funds...',
                ),
                const SizedBox(height: AppSpacing.s16),
                const AppTableSkeleton(rows: 4),
              ],
            )
          else if (_errorMessage != null && _snapshot == null)
            AppCard(
              child: AppErrorState(
                title: 'Unable to Load Broker Portfolio',
                description: _errorMessage!,
                onRetry: () => _fetchAccountPortfolio(selectedAccount),
              ),
            )
          else if (_snapshot != null) ...[
            if (_errorMessage != null || _snapshot!.errorMessage != null) ...[
              AppFeedbackBanner(
                title: 'Sync Warning',
                message: _errorMessage ?? _snapshot!.errorMessage!,
                variant: AppFeedbackVariant.warning,
                action: AppButton(
                  text: 'Retry',
                  variant: AppButtonVariant.outlined,
                  size: AppButtonSize.small,
                  onPressed: () => _fetchAccountPortfolio(selectedAccount),
                ),
              ),
              const SizedBox(height: AppSpacing.s16),
            ],
            if (_activeTab == PortfolioSectionTab.all ||
                _activeTab == PortfolioSectionTab.funds) ...[
              BrokerFundsSummaryCard(funds: _snapshot!.funds),
              const SizedBox(height: AppSpacing.s24),
            ],
            if (_activeTab == PortfolioSectionTab.all ||
                _activeTab == PortfolioSectionTab.holdings) ...[
              BrokerHoldingsSection(
                accountLabel: selectedAccount.displayLabel,
                holdings: _snapshot!.holdings,
                summary: _snapshot!.holdingsSummary,
                isSimulated: _snapshot!.isSimulated,
              ),
              const SizedBox(height: AppSpacing.s24),
            ],
            if (_activeTab == PortfolioSectionTab.all ||
                _activeTab == PortfolioSectionTab.positions) ...[
              BrokerPositionsSection(
                accountLabel: selectedAccount.displayLabel,
                positions: _snapshot!.positions,
                summary: _snapshot!.positionsSummary,
                isSimulated: _snapshot!.isSimulated,
              ),
              const SizedBox(height: AppSpacing.s24),
            ],
          ],
        ],
      ],
    );
  }
}
