import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../account/data/api_broker_repository.dart';
import '../../account/screens/broker_connections_screen.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../../shared/api_parsing.dart';
import '../../shared/broker_boundary.dart';
import '../../shared/manual_broker_portal.dart';
import '../../trading/data/api_order_repository.dart';
import '../../trading/data/order_repository.dart';
import '../../trading/models/trading_models.dart';
import '../../trading/widgets/broker_account_selector.dart';
import '../data/api_recommendation_repository.dart';
import '../data/recommendation_repository.dart';
import '../data/suggestion_decision_repository.dart';
import '../models/recommendation_models.dart';

/// Read-only Recommendation Details screen enforcing the Intuvane workflow:
/// 1. User reviews complete researcher-defined strategy & expandable leg details.
/// 2. User selects an eligible connected broker account (when required) and
///    explicitly confirms `Place All` to submit eligible strategy legs, or taps
///    `Close` to exit without placing orders or altering recommendation status.
class RecommendationDetailScreen extends StatefulWidget {
  RecommendationDetailScreen({
    super.key,
    required this.recommendation,
    this.recommendationRepository,
    SuggestionDecisionRepository? decisionRepository,
    this.brokerRepository,
    this.orderRepository,
    this.onOpenAccount,
    this.onOpenOrders,
    this.clock,
  }) : decisionRepository =
           decisionRepository ??
           LocalSuggestionDecisionRepository(persistToStorage: false);

  final WiseRecommendation recommendation;
  final RecommendationRepository? recommendationRepository;
  final SuggestionDecisionRepository decisionRepository;
  final BrokerConnectionRepository? brokerRepository;
  final OrderRepository? orderRepository;
  final VoidCallback? onOpenAccount;
  final VoidCallback? onOpenOrders;
  final DateTime Function()? clock;

  @override
  State<RecommendationDetailScreen> createState() =>
      _RecommendationDetailScreenState();
}

class _RecommendationDetailScreenState
    extends State<RecommendationDetailScreen> {
  late WiseRecommendation _recommendation;
  bool _isLoadingDetail = false;
  int _detailRequest = 0;
  String? _detailError;

  String? _selectedAccountId;
  bool _hasExplicitSelection = false;
  bool _showClearedNotice = false;
  String? _accountError;
  String? _manualAccountId;
  Object? _manualDetailScope;
  bool _isCheckingManual = false;
  String? _manualError;

  bool _isReconcilingFailedAttempt = false;
  (OrderRepository, String)? _verifiedPriorFailure;

  bool _isPlacingAll = false;
  bool _isSizingV55 = false;
  String? _executionError;
  SimulatedStrategyExecution? _executionResult;
  late String _idempotencyKey;

  @override
  void initState() {
    super.initState();
    _recommendation = widget.recommendation;
    _selectedAccountId = widget.decisionRepository
        .decisionFor(_recommendation.id)
        ?.selectedBrokerAccountId;
    if (_selectedAccountId != null) {
      _hasExplicitSelection = true;
    }
    _syncBrokerSelection(notifyState: false);
    _resetIdempotencyKey();
    widget.brokerRepository?.addListener(_onBrokerRepoChanged);
    _fetchDetailIfAvailable();
  }

  @override
  void didUpdateWidget(covariant RecommendationDetailScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.brokerRepository != oldWidget.brokerRepository) {
      _manualAccountId = null;
      oldWidget.brokerRepository?.removeListener(_onBrokerRepoChanged);
      widget.brokerRepository?.addListener(_onBrokerRepoChanged);
      _syncBrokerSelection(notifyState: false);
    }
    if (widget.recommendation.id != oldWidget.recommendation.id) {
      _recommendation = widget.recommendation;
      _manualAccountId = null;
      _manualDetailScope = null;
      _manualError = null;
      _verifiedPriorFailure = null;
      _isPlacingAll = false;
      _executionError = null;
      _executionResult = null;
      _selectedAccountId = widget.decisionRepository
          .decisionFor(_recommendation.id)
          ?.selectedBrokerAccountId;
      _hasExplicitSelection = _selectedAccountId != null;
      _syncBrokerSelection(notifyState: false);
      _resetIdempotencyKey();
      _fetchDetailIfAvailable();
    } else if (widget.recommendationRepository !=
        oldWidget.recommendationRepository) {
      _manualAccountId = null;
      _fetchDetailIfAvailable();
    }
  }

  @override
  void dispose() {
    widget.brokerRepository?.removeListener(_onBrokerRepoChanged);
    super.dispose();
  }

  void _resetIdempotencyKey() {
    final now = (widget.clock ?? DateTime.now)();
    _idempotencyKey =
        'rec-${_recommendation.id}-v${_recommendation.version}-${_selectedAccountId ?? 'none'}-${now.microsecondsSinceEpoch}';
  }

  Future<void> _fetchDetailIfAvailable() async {
    final request = ++_detailRequest;
    final repo = widget.recommendationRepository;
    final id = _recommendation.id;
    final readScope = repo is ApiRecommendationRepository
        ? repo.strategyReadScope
        : null;
    _manualDetailScope = null;
    if (repo == null || _recommendation.isSimulatedDemo) {
      _isLoadingDetail = false;
      _detailError = null;
      return;
    }

    setState(() {
      _isLoadingDetail = true;
      _detailError = null;
    });
    try {
      final fetched = await repo.fetchById(id);
      if (!mounted || request != _detailRequest) return;
      setState(() {
        if (fetched?.id == id) {
          _recommendation = fetched!;
          if (repo is ApiRecommendationRepository &&
              repo == widget.recommendationRepository &&
              readScope == repo.strategyReadScope) {
            _manualDetailScope = readScope;
          }
        }
        _isLoadingDetail = false;
      });
    } catch (error) {
      if (!mounted || request != _detailRequest) return;
      setState(() {
        _isLoadingDetail = false;
        _detailError = ApiParsing.friendlyError(
          error,
          fallback: 'Unable to refresh recommendation details.',
        );
      });
    }
  }

  void _onBrokerRepoChanged() {
    if (!mounted) return;
    _syncBrokerSelection(notifyState: true);
  }

  BrokerSelectionState _computeSelectionState() {
    final repo = widget.brokerRepository;
    if (repo == null) {
      return const BrokerSelectionState(
        usableAccounts: <ConnectedBrokerAccount>[],
        allAccounts: <ConnectedBrokerAccount>[],
        selectedAccountId: null,
        selectedAccount: null,
        hasExplicitSelection: false,
        selectionClearedNotice: false,
      );
    }
    return BrokerAccountSelectionHelper.reconcile(
      allAccounts: _recommendation.isHybrid
          ? repo.accounts
                .where(
                  (account) =>
                      account.brokerCode.toUpperCase() == 'ZERODHA' &&
                      !account.isSimulated &&
                      account.organizationId != null &&
                      repo is ApiBrokerConnectionRepository &&
                      account.organizationId == repo.activeOrganizationId,
                )
                .toList()
          : repo.accounts,
      currentSelectedId: _selectedAccountId,
      hasExplicitSelection: _hasExplicitSelection,
    );
  }

  void _syncBrokerSelection({required bool notifyState}) {
    final next = _computeSelectionState();
    _selectedAccountId = next.selectedAccountId;
    _hasExplicitSelection = next.hasExplicitSelection;
    if (next.selectionClearedNotice) {
      _showClearedNotice = true;
    } else if (next.selectedAccount != null || next.hasNoUsableAccounts) {
      _showClearedNotice = false;
    }
    if (next.selectedAccount != null) {
      _accountError = null;
    }
    if (notifyState && mounted) {
      setState(() {});
    }
  }

  Future<void> _openBrokerConnections() async {
    final repo = widget.brokerRepository;
    if (repo != null) {
      await Navigator.of(context).push<bool>(
        MaterialPageRoute<bool>(
          builder: (_) => BrokerConnectionsScreen(
            brokerRepository: repo,
            returnToOrderReview: true,
          ),
        ),
      );
      if (!mounted) return;
      _syncBrokerSelection(notifyState: true);
      _resetIdempotencyKey();
      return;
    }
    if (widget.onOpenAccount != null) {
      Navigator.of(context).pop();
      widget.onOpenAccount!();
    }
  }

  bool _requiresVerification(SuggestionExecutionStatusCheck check) =>
      check.requiresFailureVerification &&
      _verifiedPriorFailure !=
          (widget.orderRepository, check.failedExecutions.first.id);

  Future<void> _verifyFailedAttempt(
    List<SimulatedStrategyExecution> failedExecutions,
  ) async {
    final orderRepo = widget.orderRepository;
    if (orderRepo == null || failedExecutions.isEmpty) return;

    setState(() => _isReconcilingFailedAttempt = true);
    try {
      final checked = await orderRepo.reconcileExecution(
        failedExecutions.first.id,
      );
      if (!mounted) return;
      setState(() {
        _isReconcilingFailedAttempt = false;
        _verifiedPriorFailure =
            widget.orderRepository == orderRepo &&
                checked?.id == failedExecutions.first.id &&
                checked?.status == StrategyExecutionStatus.failed
            ? (orderRepo, failedExecutions.first.id)
            : null;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _isReconcilingFailedAttempt = false;
      });
    }
  }

  void _handleCloseTap() {
    if (_isPlacingAll) return;
    Navigator.of(context).maybePop();
  }

  Future<void> _handlePlaceAllTap(
    DateTime now,
    ConnectedBrokerAccount selectedAccount,
    List<RecommendationLegModel> eligibleLegs,
  ) async {
    final orderRepo = widget.orderRepository;
    if (orderRepo == null ||
        _isPlacingAll ||
        _isCheckingManual ||
        _isSizingV55 ||
        _executionResult != null ||
        !_recommendation.isActionableAt(now) ||
        _recommendation.isLocked ||
        (_recommendation.isHybrid &&
            (!_recommendation.hybridExecutionEnabled ||
                selectedAccount.isSimulated ||
                selectedAccount.brokerCode.toUpperCase() != 'ZERODHA')) ||
        !selectedAccount.isUsableForOrders ||
        !selectedAccount.supportsOrders) {
      return;
    }

    final reviewed = _recommendation;
    final reviewedLegs = List<RecommendationLegModel>.unmodifiable(
      eligibleLegs,
    );
    final reviewedIdempotencyKey = _idempotencyKey;

    final legCount = reviewedLegs.isNotEmpty
        ? reviewedLegs.length
        : reviewed.resolvedLegCount;
    final client = selectedAccount.displayClientId;
    final maskedClient = client.isEmpty
        ? ''
        : ' · ••••${client.length > 4 ? client.substring(client.length - 4) : ''}';
    final alias = selectedAccount.accountAlias.trim();
    final reviewAccount =
        '${selectedAccount.brokerName}'
        '${alias.isEmpty ? '' : ' · $alias'}$maskedClient';
    final estimate = reviewed.estimatedCapital;
    final isShoonya = selectedAccount.brokerCode.toUpperCase() == 'SHOONYA';
    final limitFormKey = GlobalKey<FormState>();
    final limitPrices = <int, String>{};
    final investorQuantity = reviewed.investorDefinedQuantity;
    int? chosenLots;
    int quantityFor(RecommendationLegModel leg) =>
        ((chosenLots ?? 0) > 0 ? chosenLots! : 0) * leg.recommendedQuantity;
    final canReviewShoonya =
        reviewedLegs.isNotEmpty && reviewedLegs.length == reviewed.legs.length;
    final kiteEquity =
        selectedAccount.brokerCode.toUpperCase() == 'ZERODHA' &&
        reviewed.category == RecommendationCategory.equity;
    double? entryLimit(RecommendationLegModel leg) {
      final value = leg.transactionType.toUpperCase() == 'BUY'
          ? leg.entryPriceMin ?? leg.entryPriceMax
          : leg.entryPriceMax ?? leg.entryPriceMin;
      return value != null && value.isFinite && value > 0 ? value : null;
    }

    final missingLimit =
        kiteEquity &&
        (reviewedLegs.isEmpty ||
            reviewedLegs.any((leg) => entryLimit(leg) == null));

    final isV55 =
        reviewed.recommendationCode.startsWith('V55-SIGNAL-') ||
        reviewed.recommendationCode.startsWith('HYBRID-SIGNAL-') ||
        reviewed.isHybrid;
    Map<String, dynamic>? size;
    if (isV55) {
      if (orderRepo is! ApiOrderRepository || !kiteEquity || missingLimit) {
        setState(
          () => _executionError = 'Select your connected Kite account for V55.',
        );
        return;
      }
      setState(() {
        _isSizingV55 = true;
        _executionError = null;
      });
      try {
        size = await orderRepo.previewV55Size(reviewed.id, selectedAccount.id);
        if (!mounted ||
            !identical(_recommendation, reviewed) ||
            _selectedAccountId != selectedAccount.id) {
          return;
        }
        if (size['quantity'] is! int || size['ticket'] is! String) {
          throw StateError('Missing V55 sizing');
        }
      } catch (error) {
        if (mounted) {
          setState(
            () => _executionError = ApiParsing.friendlyError(
              error,
              fallback: 'Kite sizing is unavailable. No order sent.',
            ),
          );
        }
        return;
      } finally {
        if (mounted) setState(() => _isSizingV55 = false);
      }
    }
    final v55Size = size;
    if (investorQuantity &&
        (!canReviewShoonya || orderRepo is! ApiOrderRepository)) {
      setState(
        () => _executionError = 'A complete current order review is required for investor-selected quantity.',
      );
      return;
    }
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => StatefulBuilder(
        builder: (dialogContext, setReviewState) => AlertDialog(
          scrollable: true,
          title: Text(
            isShoonya
                ? 'Review Shoonya Limit Orders'
                : 'Place All Eligible Orders',
          ),
          content: Form(
            key: limitFormKey,
            child: SizedBox(
              width: 500,
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(
                    reviewed.displayTitle,
                    style: Theme.of(dialogContext).textTheme.titleMedium,
                  ),
                  const SizedBox(height: AppSpacing.s8),
                  AppInfoRow(
                    label: 'Selected broker account',
                    value: reviewAccount,
                  ),
                  const AppDivider(),
                  AppInfoRow(label: 'Eligible legs', value: '$legCount'),
                  const AppDivider(),
                  if (v55Size != null) ...[
                    const Text(
                      'Sizing expires after 35 seconds or when the signal closes, whichever comes first. Review again if needed.',
                    ),
                    if (reviewed.isHybrid)
                      const Text(
                        'Kite will submit an immediate-or-cancel limit entry. Unfilled shares will be cancelled. The stop and target are reference prices.',
                      ),
                    const SizedBox(height: AppSpacing.s8),
                    AppInfoRow(
                      label: 'Kite cash used for sizing',
                      value: InrFormatter.format(
                        double.parse(v55Size['cash'].toString()),
                      ),
                    ),
                    AppInfoRow(
                      label: 'Risk budget (0.5%)',
                      value: InrFormatter.format(
                        double.parse(v55Size['risk_budget'].toString()),
                      ),
                    ),
                    AppInfoRow(
                      label: 'Modeled risk including buffer',
                      value: InrFormatter.format(
                        double.parse(v55Size['planned_risk'].toString()),
                      ),
                    ),
                    const Text(
                      'Risk is an estimate. A price gap can increase the loss.',
                    ),
                    const AppDivider(),
                  ],
                  if (investorQuantity) ...[
                    TextFormField(
                      key: const ValueKey('investor-order-quantity'),
                      decoration: InputDecoration(
                        labelText: reviewedLegs.length > 1
                            ? 'Number of baskets'
                            : (reviewedLegs.first.quantityType.toUpperCase() ==
                                      'LOTS'
                                  ? 'Lots'
                                  : 'Shares / units'),
                        helperText: 'You choose the quantity; the strategy leg ratios stay unchanged.',
                      ),
                      keyboardType: TextInputType.number,
                      onChanged: (value) => setReviewState(
                        () => chosenLots = int.tryParse(value.trim()),
                      ),
                      validator: (value) {
                        final n = int.tryParse(value?.trim() ?? '');
                        if (n == null ||
                            n < 1 ||
                            n > 2147483647 ||
                            reviewedLegs.any(
                              (leg) =>
                                  n *
                                      leg.recommendedQuantity *
                                      (leg.quantityType.toUpperCase() == 'LOTS'
                                          ? leg.lotSize
                                          : 1) >
                                  2147483647,
                            )) {
                          return 'Enter a valid positive whole quantity.';
                        }
                        return null;
                      },
                    ),
                    const Text(
                      'Broker margin is not verified here. Review order value and available funds before confirming.',
                    ),
                    const AppDivider(),
                  ],
                  if (v55Size == null && !investorQuantity)
                    AppInfoRow(
                      label: 'Strategy estimate',
                      value: estimate == null
                          ? 'Not available'
                          : InrFormatter.format(estimate),
                    ),
                  if (estimate != null && v55Size == null && !investorQuantity)
                    Text(
                      'Analyst estimate only. Broker margin may differ.',
                      style: Theme.of(dialogContext).textTheme.bodySmall,
                    ),
                  if (v55Size != null &&
                      v55Size['daily_turnover_remaining'] != null)
                    AppInfoRow(
                      label: 'Remaining daily entry allowance',
                      value: InrFormatter.format(
                        double.parse(
                          v55Size['daily_turnover_remaining'].toString(),
                        ),
                      ),
                    ),
                  const SizedBox(height: AppSpacing.s16),
                  if (isShoonya)
                    Text(
                      canReviewShoonya
                          ? 'Shoonya accepts day limit orders here. Enter your own limit price for each order. Orders may remain unfilled.'
                          : 'The complete set of recommendation legs is not available for Shoonya order review.',
                      style: Theme.of(dialogContext).textTheme.bodySmall,
                    ),
                  if (reviewedLegs.isNotEmpty) ...[
                    Text(
                      'Orders to review',
                      style: Theme.of(dialogContext).textTheme.titleSmall,
                    ),
                    const SizedBox(height: AppSpacing.s4),
                    for (final leg in reviewedLegs) ...[
                      const AppDivider(),
                      AppInfoRow(
                        label: '${leg.transactionType} ${leg.tradingSymbol}',
                        value: investorQuantity
                            ? (chosenLots == null || chosenLots! < 1
                                  ? 'Choose quantity above'
                                  : '${quantityFor(leg)} ${leg.quantityType.toLowerCase()} (${quantityFor(leg) * (leg.quantityType.toUpperCase() == 'LOTS' ? leg.lotSize : 1)} units)')
                            : reviewed.category == RecommendationCategory.equity
                            ? '${v55Size?['quantity'] ?? leg.recommendedQuantity} shares · ${leg.productType}'
                            : '${leg.recommendedQuantity} ${leg.quantityType.toLowerCase()} · ${leg.productType}',
                      ),
                      AppInfoRow(
                        label: 'Entry Range',
                        value: _formatLegEntryRangeValue(leg),
                      ),
                      if (kiteEquity) ...[
                        if (entryLimit(leg) case final double price) ...[
                          AppInfoRow(
                            label: leg.transactionType.toUpperCase() == 'BUY'
                                ? 'Buy limit per share (maximum)'
                                : 'Sell limit per share (minimum)',
                            value: InrFormatter.format(price),
                          ),
                          AppInfoRow(
                            label: 'Order value at limit before fees',
                            value: InrFormatter.format(
                              price *
                                  ((v55Size?['quantity'] as int?) ??
                                      (investorQuantity
                                          ? quantityFor(leg)
                                          : leg.recommendedQuantity)),
                            ),
                          ),
                        ] else
                          const Text(
                            'Entry price missing. Ask the analyst to update this leg.',
                          ),
                      ],
                      AppInfoRow(
                        label: 'Take Profit',
                        value: _formatLegPointValue(leg.targetPrice),
                      ),
                      AppInfoRow(
                        label: 'Stop Loss',
                        value: _formatLegPointValue(leg.stopLossPrice),
                      ),
                      if (isShoonya && canReviewShoonya)
                        Padding(
                          padding: const EdgeInsets.only(bottom: AppSpacing.s8),
                          child: TextFormField(
                            key: ValueKey(
                              'shoonya-limit-price-${leg.legNumber}',
                            ),
                            decoration: InputDecoration(
                              labelText: 'Limit price for ${leg.tradingSymbol}',
                              prefixText: '₹ ',
                            ),
                            keyboardType: const TextInputType.numberWithOptions(
                              decimal: true,
                            ),
                            onChanged: (value) =>
                                limitPrices[leg.legNumber] = value.trim(),
                            validator: (value) {
                              final price = value?.trim() ?? '';
                              if (!RegExp(r'^\d{1,10}(\.\d{1,4})?$')
                                      .hasMatch(price) ||
                                  (double.tryParse(price) ?? 0) <= 0) {
                                return 'Enter a positive limit price (up to 4 decimals).';
                              }
                              return null;
                            },
                          ),
                        ),
                    ],
                  ],
                  if (kiteEquity)
                    const Text(
                      'Day limit orders can remain open or fill partially. Check Kite before retrying.',
                    ),
                  const SizedBox(height: AppSpacing.s8),
                  Text(
                    'Entry orders only. Take Profit and Stop Loss are reference levels. '
                    'You must set exits separately in your broker account.',
                    style: Theme.of(dialogContext).textTheme.bodySmall,
                  ),
                ],
              ),
            ),
          ),
          actions: [
            AppButton(
              text: 'Cancel',
              variant: AppButtonVariant.outlined,
              onPressed: () => Navigator.of(dialogContext).pop(false),
            ),
            if (orderRepo is ApiOrderRepository &&
                selectedAccount.brokerCode.toUpperCase() == 'ZERODHA' &&
                reviewed.category == RecommendationCategory.equity)
              AppButton(
                text: 'Test exits (mock)',
                variant: AppButtonVariant.outlined,
                onPressed: () {
                  Navigator.of(dialogContext).pop(false);
                  final preview = orderRepo.previewKiteExits(reviewed.id);
                  showDialog<void>(
                    context: context,
                    builder: (previewContext) => AlertDialog(
                      scrollable: true,
                      title: const Text('Mock exits · No orders sent'),
                      content: FutureBuilder<String>(
                        future: preview,
                        builder: (_, result) => Text(
                          result.hasError
                              ? 'Preview unavailable. No order was sent.'
                              : result.hasData
                              ? 'Two separate price scenarios per leg. '
                                    'Each assumes a fill at the trigger price. '
                                    'Real orders may fill differently or stay open.\n\n${result.data}'
                              : 'Testing stop loss and take profit…',
                        ),
                      ),
                      actions: [
                        AppButton(
                          text: 'Done',
                          onPressed: () => Navigator.of(previewContext).pop(),
                        ),
                      ],
                    ),
                  );
                },
              ),
            AppButton(
              text: isShoonya
                  ? 'Confirm & Place Limit Orders'
                  : reviewed.isHybrid
                  ? 'Confirm & Place Kite Entry'
                  : 'Confirm & Place All',
              onPressed: missingLimit || (isShoonya && !canReviewShoonya)
                  ? null
                  : () {
                      if ((isShoonya || investorQuantity) &&
                          !(limitFormKey.currentState?.validate() ?? false)) {
                        return;
                      }
                      Navigator.of(dialogContext).pop(true);
                    },
            ),
          ],
        ),
      ),
    );
    if (confirmed != true || !mounted) return;
    // Never attach a new recommendation version or account to an old review.
    final current = SuggestionExecutionStatusCheck.evaluate(
      recommendationId: reviewed.id,
      executions: orderRepo.strategyExecutions,
    );
    if (current.hasBlockingExecution ||
        _requiresVerification(current) ||
        !identical(_recommendation, reviewed) ||
        widget.orderRepository != orderRepo ||
        _selectedAccountId != selectedAccount.id ||
        _idempotencyKey != reviewedIdempotencyKey ||
        !reviewed.isActionableAt((widget.clock ?? DateTime.now)()) ||
        reviewed.isLocked ||
        _isPlacingAll ||
        _executionResult != null) {
      setState(() {
        _executionError = 'Recommendation changed. Review the updated order before confirming.';
      });
      return;
    }

    setState(() {
      _isPlacingAll = true;
      _executionError = null;
    });

    try {
      final execution = v55Size != null && orderRepo is ApiOrderRepository
          ? await orderRepo.executeRecommendation(
              recommendationId: reviewed.id,
              executionMode: 'ASSISTED',
              brokerAccountId: selectedAccount.id,
              brokerAccountLabel: selectedAccount.displayLabel,
              brokerName: selectedAccount.brokerName,
              recommendationCode: reviewed.recommendationCode,
              recommendationVersion: reviewed.version,
              strategyName: reviewed.title,
              underlyingSymbol: reviewed.underlyingSymbol,
              expiryDate: reviewed.expiryDate,
              idempotencyKey: reviewedIdempotencyKey,
              v55SizeTicket: v55Size['ticket'] as String,
            )
          : investorQuantity && orderRepo is ApiOrderRepository
          ? await orderRepo.executeRecommendation(
              recommendationId: reviewed.id,
              executionMode: 'ASSISTED',
              brokerAccountId: selectedAccount.id,
              brokerAccountLabel: selectedAccount.displayLabel,
              brokerName: selectedAccount.brokerName,
              recommendationCode: reviewed.recommendationCode,
              recommendationVersion: reviewed.version,
              strategyName: reviewed.title,
              underlyingSymbol: reviewed.underlyingSymbol,
              expiryDate: reviewed.expiryDate,
              lots: chosenLots!,
              investorQuantityConfirmed: true,
              idempotencyKey: reviewedIdempotencyKey,
              limitPrices: isShoonya ? limitPrices : null,
            )
          : await orderRepo.executeRecommendation(
              recommendationId: reviewed.id,
              executionMode: 'ASSISTED',
              brokerAccountId: selectedAccount.id,
              brokerAccountLabel: selectedAccount.displayLabel,
              brokerName: selectedAccount.brokerName,
              recommendationCode: reviewed.recommendationCode,
              recommendationVersion: reviewed.version,
              strategyName: reviewed.title,
              underlyingSymbol: reviewed.underlyingSymbol,
              expiryDate: reviewed.expiryDate,
              lots: 1,
              idempotencyKey: reviewedIdempotencyKey,
              limitPrices: isShoonya ? limitPrices : null,
            );
      if (!mounted) return;
      setState(() {
        _executionResult = execution;
        _isPlacingAll = false;
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _isPlacingAll = false;
        _executionError = ApiParsing.friendlyError(
          error,
          fallback: 'Order submission did not complete. Verify status in My Trades before attempting again.',
        );
      });
    }
  }

  // Manual review is a separate read-only path. Only a fresh, tenant-scoped
  // API response and explicit server account eligibility can open this path.
  bool _manualRecommendationEligible(WiseRecommendation rec, DateTime now) {
    final code = rec.recommendationCode.toUpperCase();
    if (rec.investorDefinedQuantity ||
        rec.isSimulatedDemo ||
        rec.isLocked ||
        !rec.isActionableAt(now) ||
        rec.publishedAt.isAfter(now) ||
        (rec.entryStart?.isAfter(now) ?? false) ||
        code.startsWith('V55') ||
        code.startsWith('HYBRID-') ||
        code.startsWith('RADAR-') ||
        rec.legs.isEmpty ||
        (rec.legCount != null && rec.legs.length != rec.legCount)) {
      return false;
    }
    // Never present a partial basket or a potentially already filled leg as a
    // fresh manual order. The reviewed quantities must be analyst-published.
    return rec.legs.every((leg) {
      final status = rec.resolveLegStatus(leg, now);
      final price = [
        leg.entryPriceMin,
        leg.entryPriceMax,
      ].any((value) => value != null && value.isFinite && value > 0);
      return (status == ResolvedLegStatus.active ||
              status == ResolvedLegStatus.pending) &&
          leg.tradingSymbol.trim().isNotEmpty &&
          leg.exchangeCode.trim().isNotEmpty &&
          const {'BUY', 'SELL'}.contains(leg.transactionType.toUpperCase()) &&
          const {'UNITS', 'LOTS'}.contains(leg.quantityType.toUpperCase()) &&
          leg.recommendedQuantity > 0 &&
          leg.lotSize > 0 &&
          price;
    });
  }

  bool _manualOrderHistoryClear(WiseRecommendation rec) {
    final repo = widget.orderRepository;
    if (repo is! ApiOrderRepository ||
        repo.isLoading ||
        !repo.hasLoaded ||
        repo.errorMessage != null ||
        _executionResult != null) {
      return false;
    }
    final check = SuggestionExecutionStatusCheck.evaluate(
      recommendationId: rec.id,
      executions: repo.strategyExecutions,
    );
    return !check.hasBlockingExecution && !_requiresVerification(check);
  }

  List<ConnectedBrokerAccount> _manualAccounts(
    WiseRecommendation rec,
    DateTime now,
  ) {
    final recRepo = widget.recommendationRepository;
    final brokerRepo = widget.brokerRepository;
    final orderRepo = widget.orderRepository;
    if (recRepo is! ApiRecommendationRepository ||
        brokerRepo is! ApiBrokerConnectionRepository ||
        orderRepo is! ApiOrderRepository ||
        recRepo.organizationId == null ||
        recRepo.organizationId != brokerRepo.activeOrganizationId ||
        recRepo.organizationId != orderRepo.organizationId ||
        _manualDetailScope == null ||
        _manualDetailScope != recRepo.strategyReadScope ||
        _isLoadingDetail ||
        _detailError != null ||
        brokerRepo.isLoading ||
        !brokerRepo.hasLoaded ||
        brokerRepo.errorMessage != null ||
        !_manualRecommendationEligible(rec, now) ||
        !_manualOrderHistoryClear(rec)) {
      return const [];
    }
    return brokerRepo.accounts
        .where(
          (account) =>
              account.organizationId == recRepo.organizationId &&
              account.status == BrokerAccountStatus.connected &&
              !account.isSimulated &&
              !account.supportsOrders &&
              account.manualOrderReviewAllowed &&
              !account.hasPendingClientId &&
              account.displayClientId.isNotEmpty &&
              (account.tokenExpiry?.isAfter(now) ?? true) &&
              manualBrokerPortalUri(account.brokerCode) != null,
        )
        .toList(growable: false);
  }

  // Re-fetch both sources before displaying and again before opening the URL.
  // Any tenant, account, recommendation, expiry or pause change fails closed.
  Future<ConnectedBrokerAccount?> _recheckManualReview(
    WiseRecommendation reviewed,
    ConnectedBrokerAccount selected,
  ) async {
    final recRepo = widget.recommendationRepository;
    final brokerRepo = widget.brokerRepository;
    final orderRepo = widget.orderRepository;
    if (recRepo is! ApiRecommendationRepository ||
        brokerRepo is! ApiBrokerConnectionRepository ||
        orderRepo is! ApiOrderRepository) {
      return null;
    }
    final scope = recRepo.strategyReadScope;
    final fingerprint = reviewed.parameterFingerprint;
    final exchanges = reviewed.legs.map((leg) => leg.exchangeCode).join('|');
    try {
      await orderRepo
          .refresh(); // GET-only duplicate/failed-order history refresh.
      final fetched = await recRepo.fetchById(reviewed.id);
      await brokerRepo.refresh();
      if (!mounted ||
          widget.recommendationRepository != recRepo ||
          widget.brokerRepository != brokerRepo ||
          widget.orderRepository != orderRepo ||
          recRepo.strategyReadScope != scope ||
          _manualAccountId != selected.id ||
          _isPlacingAll ||
          _isSizingV55 ||
          _recommendation.id != reviewed.id ||
          fetched?.id != reviewed.id) {
        return null;
      }
      final latest = fetched!;
      setState(() {
        _recommendation = latest;
        _manualDetailScope = scope;
      });
      if (latest.parameterFingerprint != fingerprint ||
          latest.legs.map((leg) => leg.exchangeCode).join('|') != exchanges ||
          latest.entryStart != reviewed.entryStart ||
          latest.status != reviewed.status)
        return null;
      final accounts = _manualAccounts(
        latest,
        (widget.clock ?? DateTime.now)(),
      );
      for (final account in accounts) {
        if (account.id == selected.id &&
            account.brokerCode == selected.brokerCode &&
            account.displayClientId == selected.displayClientId &&
            account.organizationId == selected.organizationId) {
          return account;
        }
      }
    } catch (_) {
      // A failed refresh must not open a stale or unverified order review.
    }
    return null;
  }

  Future<void> _handleManualReview(ConnectedBrokerAccount selected) async {
    if (_isCheckingManual || _isPlacingAll || _isSizingV55) return;
    final reviewed = _recommendation;
    setState(() {
      _isCheckingManual = true;
      _manualError = null;
    });
    try {
      final account = await _recheckManualReview(reviewed, selected);
      if (!mounted) return;
      if (account == null) {
        setState(
          () => _manualError = 'Review unavailable. The recommendation or broker account changed.',
        );
        return;
      }
      final current = _recommendation;
      final confirmed = await showDialog<bool>(
        context: context,
        builder: (dialogContext) => AlertDialog(
          scrollable: true,
          title: const Text('Manual order review'),
          content: SizedBox(
            width: 500,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text(current.displayTitle),
                AppInfoRow(
                  label: 'Selected broker account',
                  value: _manualAccountLabel(account),
                ),
                const AppDivider(),
                for (final leg in current.legs) ...[
                  AppInfoRow(
                    label: '${leg.transactionType} ${leg.tradingSymbol}',
                    value: '${leg.exchangeCode} / ${leg.productType}',
                  ),
                  AppInfoRow(
                    label: 'Published quantity',
                    value: leg.quantityType.toUpperCase() == 'LOTS'
                        ? '${leg.recommendedQuantity} lots (${leg.recommendedQuantity * leg.lotSize} units)'
                        : '${leg.recommendedQuantity} units',
                  ),
                  AppInfoRow(
                    label: 'Published entry range (reference)',
                    value: _formatLegEntryRangeValue(leg),
                  ),
                  const AppDivider(),
                ],
                const Text(
                  'Review the current price, quantity, account and risk in the broker portal. '
                  'You must enter and confirm each order yourself there. '
                  'No order has been sent, and Intuvane cannot confirm or track '
                  'a manually submitted order here. Check your broker order book before repeating.',
                ),
              ],
            ),
          ),
          actions: [
            AppButton(
              text: 'Cancel',
              variant: AppButtonVariant.outlined,
              onPressed: () => Navigator.of(dialogContext).pop(false),
            ),
            AppButton(
              text: 'Open official broker portal',
              onPressed: () => Navigator.of(dialogContext).pop(true),
            ),
          ],
        ),
      );
      if (confirmed != true || !mounted) return;
      final verified = await _recheckManualReview(current, account);
      if (!mounted) return;
      if (verified == null) {
        setState(
          () => _manualError = 'Review unavailable. The recommendation or broker account changed.',
        );
        return;
      }
      final opened = await openManualBrokerPortal(verified.brokerCode);
      if (!mounted) return;
      if (!opened) {
        setState(
          () => _manualError =
              'Unable to open the broker portal. No order was sent.',
        );
      }
    } finally {
      if (mounted) setState(() => _isCheckingManual = false);
    }
  }

  String _manualAccountLabel(ConnectedBrokerAccount account) {
    final alias = account.accountAlias.trim();
    final client = account.displayClientId;
    final masked = client.length > 4
        ? '••••${client.substring(client.length - 4)}'
        : '••••';
    return '${account.brokerName}${alias.isEmpty ? '' : ' / $alias'} ($masked)';
  }

  Widget _buildManualReviewCard(List<ConnectedBrokerAccount> accounts) {
    final selected = accounts
        .where((a) => a.id == _manualAccountId)
        .firstOrNull;
    return AppCard(
      header: const AppSectionHeader(
        title: 'Manual broker review',
        subtitle: 'Direct placement is unavailable for these connected accounts. Review only, then submit manually with your broker.',
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          AppDropdown<String?>(
            label: 'Manual broker account',
            isRequired: true,
            hintText: 'Choose a manual broker account',
            value: selected?.id,
            items: [
              for (final account in accounts)
                DropdownMenuItem<String?>(
                  value: account.id,
                  child: Text(_manualAccountLabel(account)),
                ),
            ],
            onChanged: _isCheckingManual
                ? null
                : (id) => setState(() {
                    _manualAccountId = id;
                    _manualError = null;
                  }),
          ),
          const SizedBox(height: AppSpacing.s12),
          AppButton(
            text: _isCheckingManual
                ? 'Checking review...'
                : 'Review for manual order',
            variant: AppButtonVariant.outlined,
            enabled:
                selected != null &&
                !_isCheckingManual &&
                !_isPlacingAll &&
                !_isSizingV55,
            onPressed: selected == null
                ? null
                : () => _handleManualReview(selected),
          ),
        ],
      ),
    );
  }

  String _legRejectionMessage(String? remarks) {
    final reason = (remarks ?? '')
        .replaceAll(RegExp(r'\[[^\]\r\n]*\]\(https?://[^\s)]+\)'), '')
        .trim();
    return reason.isEmpty
        ? 'No rejection reason was provided. Check My Trades for updates.'
        : reason;
  }

  AppStatusVariant _stateVariant(SuggestionEffectiveState state) {
    return switch (state) {
      SuggestionEffectiveState.newSuggestion => AppStatusVariant.info,
      SuggestionEffectiveState.accepted => AppStatusVariant.success,
      SuggestionEffectiveState.updated => AppStatusVariant.warning,
      SuggestionEffectiveState.declined => AppStatusVariant.neutral,
      SuggestionEffectiveState.expired => AppStatusVariant.neutral,
      SuggestionEffectiveState.cancelled => AppStatusVariant.danger,
      SuggestionEffectiveState.paused => AppStatusVariant.warning,
      SuggestionEffectiveState.closed => AppStatusVariant.info,
    };
  }

  AppStatusVariant _legStatusVariant(ResolvedLegStatus status) {
    return switch (status) {
      ResolvedLegStatus.active => AppStatusVariant.success,
      ResolvedLegStatus.pending ||
      ResolvedLegStatus.partiallyExecuted ||
      ResolvedLegStatus.paused => AppStatusVariant.warning,
      ResolvedLegStatus.closed => AppStatusVariant.info,
      ResolvedLegStatus.expired => AppStatusVariant.neutral,
      ResolvedLegStatus.cancelled => AppStatusVariant.danger,
    };
  }

  IconData _legStatusIcon(ResolvedLegStatus status) {
    return switch (status) {
      ResolvedLegStatus.active => Icons.check_circle_outline_rounded,
      ResolvedLegStatus.pending => Icons.hourglass_empty_rounded,
      ResolvedLegStatus.partiallyExecuted => Icons.timelapse_rounded,
      ResolvedLegStatus.paused => Icons.pause_circle_outline_rounded,
      ResolvedLegStatus.closed => Icons.task_alt_rounded,
      ResolvedLegStatus.expired => Icons.schedule_outlined,
      ResolvedLegStatus.cancelled => Icons.cancel_outlined,
    };
  }

  AppStatusVariant _execStatusVariant(StrategyExecutionStatus status) {
    return switch (status) {
      StrategyExecutionStatus.completed => AppStatusVariant.success,
      StrategyExecutionStatus.submitted ||
      StrategyExecutionStatus.pending ||
      StrategyExecutionStatus.partiallyExecuted => AppStatusVariant.info,
      StrategyExecutionStatus.failed => AppStatusVariant.danger,
      StrategyExecutionStatus.cancelled => AppStatusVariant.neutral,
    };
  }

  AppStatusVariant _orderLegStatusVariant(StrategyLegStatus status) {
    return switch (status) {
      StrategyLegStatus.filled => AppStatusVariant.success,
      StrategyLegStatus.open ||
      StrategyLegStatus.pending ||
      StrategyLegStatus.partiallyFilled => AppStatusVariant.info,
      StrategyLegStatus.rejected => AppStatusVariant.danger,
      StrategyLegStatus.cancelled => AppStatusVariant.neutral,
    };
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);

    final palette = AppColors.of(context);
    final now = (widget.clock ?? DateTime.now)();
    final rec = _recommendation;

    final listenables = <Listenable>[
      widget.decisionRepository,
      if (widget.orderRepository != null) widget.orderRepository!,
      if (widget.brokerRepository != null) widget.brokerRepository!,
    ];

    return Scaffold(
      appBar: AppBar(title: Text(rec.displayTitle)),
      body: ListenableBuilder(
        listenable: Listenable.merge(listenables),
        builder: (context, _) {
          final effectiveState = widget.decisionRepository.resolveState(
            rec,
            now,
          );
          final decision = widget.decisionRepository.decisionFor(rec.id);
          final isExpired = rec.isExpiredAt(now);
          final isCancelled = rec.isCancelled;
          final needsRenewedAcceptance = widget.decisionRepository
              .needsRenewedAcceptance(rec, now);

          final executionCheck = SuggestionExecutionStatusCheck.evaluate(
            recommendationId: rec.id,
            executions:
                widget.orderRepository?.strategyExecutions ??
                const <SimulatedStrategyExecution>[],
          );

          final requiresVerification = _requiresVerification(executionCheck);
          final selectionState = _computeSelectionState();
          final selectedAccount = selectionState.selectedAccount;
          final eligibleBroker =
              selectedAccount != null &&
              selectedAccount.isUsableForOrders &&
              selectedAccount.supportsOrders &&
              (!rec.isHybrid || rec.hybridExecutionEnabled);

          final eligibleLegs = rec.legs
              .where((leg) {
                final status = rec.resolveLegStatus(leg, now);
                return status == ResolvedLegStatus.active ||
                    status == ResolvedLegStatus.pending ||
                    status == ResolvedLegStatus.partiallyExecuted;
              })
              .toList(growable: false);
          final hasEligibleLegs = rec.legs.isEmpty
              ? rec.resolvedLegCount > 0
              : eligibleLegs.isNotEmpty;

          final manualAccounts = _manualAccounts(rec, now);

          final strategyParamRows = <Widget>[
            if (rec.entryStart != null || rec.entryEnd != null)
              AppInfoRow(
                label: 'Entry Window',
                value:
                    '${rec.entryStart != null ? InrFormatter.formatIstTimestamp(rec.entryStart!) : 'Open'} – ${rec.entryEnd != null ? InrFormatter.formatIstTimestamp(rec.entryEnd!) : 'Ongoing'}',
              ),
            AppInfoRow(
              label: 'Analyst estimate (not broker margin)',
              value: rec.estimatedCapital != null
                  ? InrFormatter.format(rec.estimatedCapital!)
                  : 'Not available',
            ),
            AppInfoRow(label: 'Validity Horizon', value: rec.validity.label),
            AppInfoRow(label: 'Risk Profile', value: rec.riskLevel.label),
            if (rec.closedAt != null)
              AppInfoRow(
                label: 'Closed On',
                value: InrFormatter.formatDate(rec.closedAt!),
              ),
          ];

          return SingleChildScrollView(
            padding: const EdgeInsets.all(AppSpacing.s16),
            child: Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 960),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    if (_isLoadingDetail) ...[
                      const LinearProgressIndicator(),
                      const SizedBox(height: AppSpacing.s12),
                    ],
                    if (_detailError != null) ...[
                      AppFeedbackBanner(
                        title: 'Detail Sync Notice',
                        message: _detailError!,
                        variant: AppFeedbackVariant.warning,
                        action: AppButton(
                          text: 'Retry',
                          variant: AppButtonVariant.outlined,
                          size: AppButtonSize.small,
                          onPressed: _fetchDetailIfAvailable,
                        ),
                      ),
                      const SizedBox(height: AppSpacing.s16),
                    ],
                    if (isCancelled) ...[
                      AppFeedbackBanner(
                        title: 'Recommendation Cancelled by Research Desk',
                        message: executionCheck.hasBlockingExecution
                            ? 'This recommendation was cancelled by researchers. Your previously submitted execution remains tracked in My Trades, and no new orders can be initiated.'
                            : 'This recommendation was cancelled by researchers. Placing new orders is disabled.',
                        variant: AppFeedbackVariant.error,
                      ),
                      const SizedBox(height: AppSpacing.s16),
                    ] else if (isExpired) ...[
                      AppFeedbackBanner(
                        title: 'Recommendation Expired',
                        message:
                            'The validity window (${rec.entryEnd != null ? InrFormatter.formatIstTimestamp(rec.entryEnd!) : (rec.expiryDate ?? 'closed')}) has passed. Order placement is disabled.',
                        variant: AppFeedbackVariant.warning,
                      ),
                      const SizedBox(height: AppSpacing.s16),
                    ] else if (needsRenewedAcceptance) ...[
                      AppFeedbackBanner(
                        title: 'Recommendation Updated by Research Desk',
                        message:
                            'You previously accepted version v${decision?.acceptedVersion ?? 1}, and researchers published updated version v${rec.version}. Review the updated strategy and legs below before placing orders.',
                        variant: AppFeedbackVariant.warning,
                      ),
                      const SizedBox(height: AppSpacing.s16),
                    ] else if (rec.isLocked) ...[
                      AppFeedbackBanner(
                        title: 'Subscription Required',
                        message: rec.rationale.isNotEmpty ? rec.rationale : 'An active subscription plan is required to unlock and execute this recommendation.',
                        variant: AppFeedbackVariant.warning,
                      ),
                      const SizedBox(height: AppSpacing.s16),
                    ],
                    AppCard(
                      backgroundColor: palette.surfaceSubtle,
                      borderColor: palette.borderStrong,
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Wrap(
                            spacing: AppSpacing.s8,
                            runSpacing: AppSpacing.s8,
                            children: [
                              AppStatusBadge(
                                label: effectiveState.label,
                                variant: _stateVariant(effectiveState),
                              ),
                              AppStatusBadge(
                                label: rec.directionSummary,
                                variant:
                                    rec.strategyType ==
                                        RecommendationStrategyType.bearish
                                    ? AppStatusVariant.danger
                                    : AppStatusVariant.success,
                              ),
                              AppStatusBadge(
                                label: rec.category.label,
                                variant: AppStatusVariant.neutral,
                              ),
                              AppStatusBadge(
                                label: rec.validity.label,
                                variant: AppStatusVariant.neutral,
                              ),
                              AppStatusBadge(
                                label: rec.riskLevel.label,
                                variant:
                                    rec.riskLevel ==
                                        RecommendationRiskLevel.high
                                    ? AppStatusVariant.warning
                                    : AppStatusVariant.neutral,
                              ),
                            ],
                          ),
                          const SizedBox(height: AppSpacing.s12),
                          Text(
                            rec.displayTitle,
                            style: theme.textTheme.headlineSmall?.copyWith(
                              color: palette.textPrimary,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                          const SizedBox(height: AppSpacing.s4),
                          Text(
                            '${rec.underlyingSymbol} • ${rec.exchangeCode}'
                            '${rec.expiryDate != null ? ' • Expiry: ${rec.expiryDate}' : ''}'
                            ' • Published ${InrFormatter.formatDate(rec.publishedAt)}',
                            style: theme.textTheme.bodySmall?.copyWith(
                              color: palette.textSecondary,
                            ),
                          ),
                          if (rec.description.isNotEmpty) ...[
                            const SizedBox(height: AppSpacing.s12),
                            Text(
                              rec.description,
                              style: theme.textTheme.bodyMedium?.copyWith(
                                color: palette.textPrimary,
                              ),
                            ),
                          ],
                        ],
                      ),
                    ),
                    const SizedBox(height: AppSpacing.s16),
                    if (rec.rationale.isNotEmpty ||
                        (rec.riskNotes?.trim().isNotEmpty ?? false)) ...[
                      AppCard(
                        header: const AppSectionHeader(title: 'Research Brief'),
                        child: LayoutBuilder(
                          builder: (context, constraints) {
                            final thesis = rec.rationale.isEmpty
                                ? null
                                : Column(
                                    crossAxisAlignment:
                                        CrossAxisAlignment.start,
                                    children: [
                                      Text(
                                        'Analyst thesis',
                                        style: theme.textTheme.titleSmall,
                                      ),
                                      const SizedBox(height: AppSpacing.s4),
                                      Text(
                                        rec.rationale,
                                        style: theme.textTheme.bodyMedium,
                                      ),
                                    ],
                                  );
                            final risks = rec.riskNotes?.trim() ?? '';
                            final riskPanel = risks.isEmpty
                                ? null
                                : DecoratedBox(
                                    decoration: BoxDecoration(
                                      color: palette.surfaceSubtle,
                                      borderRadius: AppRadius.mediumAll,
                                      border: Border.all(color: palette.border),
                                    ),
                                    child: Padding(
                                      padding: const EdgeInsets.all(
                                        AppSpacing.s12,
                                      ),
                                      child: Column(
                                        crossAxisAlignment:
                                            CrossAxisAlignment.start,
                                        children: [
                                          Text(
                                            'Risk to watch',
                                            style: theme.textTheme.titleSmall,
                                          ),
                                          const SizedBox(height: AppSpacing.s4),
                                          Text(
                                            risks,
                                            style: theme.textTheme.bodyMedium,
                                          ),
                                        ],
                                      ),
                                    ),
                                  );
                            if (thesis == null) {
                              return riskPanel ?? const SizedBox.shrink();
                            }
                            if (riskPanel == null) return thesis;
                            if (constraints.maxWidth < 580) {
                              return Column(
                                crossAxisAlignment: CrossAxisAlignment.stretch,
                                children: [
                                  thesis,
                                  const SizedBox(height: AppSpacing.s12),
                                  riskPanel,
                                ],
                              );
                            }
                            return Row(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Expanded(flex: 3, child: thesis),
                                const SizedBox(width: AppSpacing.s16),
                                Expanded(flex: 2, child: riskPanel),
                              ],
                            );
                          },
                        ),
                      ),
                      const SizedBox(height: AppSpacing.s16),
                    ],
                    AppCard(
                      header: AppSectionHeader(
                        title: 'Strategy Legs (${rec.resolvedLegCount})',
                        subtitle: 'Tap any leg to view its Entry Range, Target Point, and Stop-Loss Point',
                      ),
                      child: rec.legs.isEmpty
                          ? const AppEmptyState(
                              title: 'Leg Details Loading or Unavailable',
                              description: 'Refresh recommendation details to load individual leg specifications.',
                            )
                          : ListView.separated(
                              shrinkWrap: true,
                              physics: const NeverScrollableScrollPhysics(),
                              itemCount: rec.legs.length,
                              separatorBuilder: (_, _) => const AppDivider(),
                              itemBuilder: (context, index) {
                                final leg = rec.legs[index];
                                final resolvedLegStatus = rec.resolveLegStatus(
                                  leg,
                                  now,
                                );

                                return ExpansionTile(
                                  key: ValueKey('rec-leg-${leg.legNumber}'),
                                  tilePadding: const EdgeInsets.symmetric(
                                    horizontal: AppSpacing.s4,
                                    vertical: AppSpacing.s4,
                                  ),
                                  childrenPadding: const EdgeInsets.fromLTRB(
                                    AppSpacing.s8,
                                    0,
                                    AppSpacing.s8,
                                    AppSpacing.s12,
                                  ),
                                  expandedAlignment: Alignment.centerLeft,
                                  title: LayoutBuilder(
                                    builder: (context, constraints) {
                                      final legTitle = Text(
                                        'Leg #${leg.legNumber}: ${leg.tradingSymbol}',
                                        style: theme.textTheme.bodyMedium
                                            ?.copyWith(
                                              color: palette.textPrimary,
                                              fontWeight: FontWeight.w600,
                                            ),
                                      );
                                      final sideBadge = AppStatusBadge(
                                        label: leg.transactionType,
                                        variant: leg.transactionType == 'BUY'
                                            ? AppStatusVariant.success
                                            : AppStatusVariant.danger,
                                      );
                                      final statusBadge = AppStatusBadge(
                                        label: resolvedLegStatus.label,
                                        variant: _legStatusVariant(
                                          resolvedLegStatus,
                                        ),
                                        icon: Icon(
                                          _legStatusIcon(resolvedLegStatus),
                                        ),
                                      );

                                      if (constraints.maxWidth < 380) {
                                        return Column(
                                          crossAxisAlignment:
                                              CrossAxisAlignment.start,
                                          children: [
                                            Wrap(
                                              spacing: AppSpacing.s8,
                                              runSpacing: AppSpacing.s4,
                                              crossAxisAlignment:
                                                  WrapCrossAlignment.center,
                                              children: [
                                                sideBadge,
                                                statusBadge,
                                              ],
                                            ),
                                            const SizedBox(
                                              height: AppSpacing.s4,
                                            ),
                                            legTitle,
                                          ],
                                        );
                                      }

                                      return Row(
                                        crossAxisAlignment:
                                            CrossAxisAlignment.center,
                                        children: [
                                          sideBadge,
                                          const SizedBox(width: AppSpacing.s8),
                                          Expanded(child: legTitle),
                                          const SizedBox(width: AppSpacing.s8),
                                          statusBadge,
                                        ],
                                      );
                                    },
                                  ),
                                  subtitle: Padding(
                                    padding: const EdgeInsets.only(
                                      top: AppSpacing.s4,
                                    ),
                                    child: Text(
                                      rec.investorDefinedQuantity
                                          ? '${leg.exchangeCode} / ${leg.productType} / Investor chooses quantity'
                                          : rec.category ==
                                                RecommendationCategory.equity
                                          ? '${leg.exchangeCode} • ${leg.productType} • Qty ${leg.recommendedQuantity}'
                                          : '${leg.exchangeCode} • ${leg.productType} • Qty ${leg.recommendedQuantity} ${leg.quantityType.toLowerCase()} (Lot ${leg.lotSize})'
                                                '${leg.optionType != null ? ' • ${leg.optionType} ${leg.strikePrice?.toStringAsFixed(0) ?? ''}' : ''}'
                                                '${leg.expiryDate != null ? ' • Exp ${leg.expiryDate}' : ''}',
                                      style: theme.textTheme.bodySmall
                                          ?.copyWith(
                                            color: palette.textSecondary,
                                          ),
                                    ),
                                  ),
                                  children: [
                                    const AppDivider(),
                                    const SizedBox(height: AppSpacing.s4),
                                    AppInfoRow(
                                      label: 'Entry Range',
                                      value: _formatLegEntryRangeValue(leg),
                                    ),
                                    const AppDivider(),
                                    AppInfoRow(
                                      label: 'Target Point',
                                      value: _formatLegPointValue(
                                        leg.targetPrice,
                                      ),
                                    ),
                                    const AppDivider(),
                                    AppInfoRow(
                                      label: 'Stop-Loss Point',
                                      value: _formatLegPointValue(
                                        leg.stopLossPrice,
                                      ),
                                    ),
                                    if (leg.notes.isNotEmpty) ...[
                                      const AppDivider(),
                                      AppInfoRow(
                                        label: 'Leg Notes',
                                        value: leg.notes,
                                      ),
                                    ],
                                  ],
                                );
                              },
                            ),
                    ),
                    const SizedBox(height: AppSpacing.s16),
                    AppCard(
                      header: const AppSectionHeader(
                        title: 'Researcher-Defined Strategy Parameters',
                        subtitle: 'Read-only parameters published by Intuvane researchers',
                      ),
                      child: Column(
                        children: [
                          for (
                            var i = 0;
                            i < strategyParamRows.length;
                            i++
                          ) ...[
                            if (i > 0) const AppDivider(),
                            strategyParamRows[i],
                          ],
                        ],
                      ),
                    ),
                    const SizedBox(height: AppSpacing.s16),
                    if (_executionResult != null) ...[
                      _buildExecutionOutcomeBanner(_executionResult!),
                      const SizedBox(height: AppSpacing.s16),
                      AppCard(
                        header: AppSectionHeader(
                          title:
                              'Execution Record: ${_executionResult!.executionCode}',
                          trailing: AppStatusBadge(
                            label: _executionResult!.status.label,
                            variant: _execStatusVariant(
                              _executionResult!.status,
                            ),
                          ),
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            if (_executionResult!.remarks != null &&
                                _executionResult!.remarks!.isNotEmpty) ...[
                              Text(
                                _executionResult!.remarks!,
                                style: theme.textTheme.bodySmall?.copyWith(
                                  color: palette.textSecondary,
                                ),
                              ),
                              const SizedBox(height: AppSpacing.s8),
                            ],
                            for (final leg in _executionResult!.legs) ...[
                              Padding(
                                padding: const EdgeInsets.symmetric(
                                  vertical: AppSpacing.s4,
                                ),
                                child: Wrap(
                                  spacing: AppSpacing.s8,
                                  runSpacing: AppSpacing.s4,
                                  alignment: WrapAlignment.spaceBetween,
                                  crossAxisAlignment: WrapCrossAlignment.center,
                                  children: [
                                    Text(
                                      'Leg #${leg.legNumber}: ${leg.tradingSymbol} (${leg.filledQuantity}/${leg.requestedQuantity})',
                                      style: theme.textTheme.bodySmall
                                          ?.copyWith(
                                            color: palette.textPrimary,
                                            fontWeight: FontWeight.w500,
                                          ),
                                    ),
                                    AppStatusBadge(
                                      label: leg.status.label,
                                      variant: _orderLegStatusVariant(
                                        leg.status,
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                              if (leg.status == StrategyLegStatus.rejected)
                                Text(
                                  _legRejectionMessage(leg.remarks),
                                  style: theme.textTheme.bodySmall?.copyWith(
                                    color: palette.textSecondary,
                                  ),
                                ),
                            ],
                            const SizedBox(height: AppSpacing.s12),
                            Wrap(
                              spacing: AppSpacing.s12,
                              runSpacing: AppSpacing.s12,
                              children: [
                                if (widget.onOpenOrders != null)
                                  AppButton(
                                    text: 'View in My Trades',
                                    variant: AppButtonVariant.outlined,
                                    onPressed: () {
                                      Navigator.of(context).pop();
                                      widget.onOpenOrders!();
                                    },
                                  ),
                                AppButton(
                                  text: 'Close',
                                  variant: AppButtonVariant.outlined,
                                  onPressed: _handleCloseTap,
                                ),
                              ],
                            ),
                          ],
                        ),
                      ),
                    ] else if (executionCheck.hasBlockingExecution) ...[
                      AppCard(
                        header: AppSectionHeader(
                          title: 'Already Executed',
                          subtitle: 'Duplicate execution is prevented across all connected broker accounts',
                          trailing: AppStatusBadge(
                            label:
                                executionCheck.blockingExecution!.status.label,
                            variant: AppStatusVariant.info,
                          ),
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              'Execution ${executionCheck.blockingExecution!.executionCode} was submitted on ${InrFormatter.formatTimestamp(executionCheck.blockingExecution!.initiatedAt)}.',
                              style: theme.textTheme.bodyMedium?.copyWith(
                                color: palette.textPrimary,
                              ),
                            ),
                            const SizedBox(height: AppSpacing.s12),
                            Wrap(
                              spacing: AppSpacing.s12,
                              runSpacing: AppSpacing.s12,
                              children: [
                                if (widget.onOpenOrders != null)
                                  AppButton(
                                    text: 'View in My Trades',
                                    variant: AppButtonVariant.outlined,
                                    onPressed: () {
                                      Navigator.of(context).pop();
                                      widget.onOpenOrders!();
                                    },
                                  ),
                                AppButton(
                                  text: 'Close',
                                  variant: AppButtonVariant.outlined,
                                  onPressed: _handleCloseTap,
                                ),
                              ],
                            ),
                          ],
                        ),
                      ),
                    ] else if (!rec.isActionableAt(now) || rec.isLocked) ...[
                      AppCard(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            AppFeedbackBanner(
                              title:
                                  'Orders Unavailable (${effectiveState.label})',
                              message:
                                  'This recommendation is ${effectiveState.label.toLowerCase()} and cannot be executed.',
                              variant: AppFeedbackVariant.info,
                            ),
                            const SizedBox(height: AppSpacing.s12),
                            Align(
                              alignment: Alignment.centerLeft,
                              child: AppButton(
                                text: 'Close',
                                variant: AppButtonVariant.outlined,
                                onPressed: _handleCloseTap,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ] else ...[
                      AppCard(
                        header: AppSectionHeader(
                          title: 'Execution & Actions',
                          subtitle: rec.isHybrid
                              ? 'Select your workspace Kite account to review the entry.'
                              : 'Select an eligible broker account and choose Place All to submit all eligible strategy legs, or Close to return without placing orders.',
                          trailing: AppStatusBadge(
                            label: effectiveState.label,
                            variant: _stateVariant(effectiveState),
                          ),
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            if (rec.isHybrid &&
                                !rec.hybridExecutionEnabled) ...[
                              const AppFeedbackBanner(
                                title: 'Hybrid Trade Review Unavailable',
                                message: 'This signal is available to review. Order placement requires an active, authorized Hybrid trade review.',
                                variant: AppFeedbackVariant.info,
                              ),
                              const SizedBox(height: AppSpacing.s16),
                            ],
                            if (requiresVerification) ...[
                              AppFeedbackBanner(
                                title: 'Prior Execution Failed / Rejected',
                                message:
                                    'A previous execution attempt (${executionCheck.failedExecutions.first.executionCode}) failed or was rejected. Verify the actual broker order status before retrying to avoid duplicate orders.',
                                variant: AppFeedbackVariant.warning,
                                action: AppButton(
                                  text: _isReconcilingFailedAttempt
                                      ? 'Verifying...'
                                      : 'Verify Broker Order Status',
                                  variant: AppButtonVariant.outlined,
                                  size: AppButtonSize.small,
                                  isLoading: _isReconcilingFailedAttempt,
                                  onPressed: () => _verifyFailedAttempt(
                                    executionCheck.failedExecutions,
                                  ),
                                ),
                              ),
                              const SizedBox(height: AppSpacing.s16),
                            ],
                            if (widget.brokerRepository != null) ...[
                              BrokerAccountSelectorCard(
                                selectionState: selectionState,
                                errorText: _accountError,
                                showClearedNotice: _showClearedNotice,
                                onAccountSelected: (accountId) {
                                  setState(() {
                                    _selectedAccountId = accountId;
                                    _hasExplicitSelection = accountId != null;
                                    _showClearedNotice = false;
                                    _accountError = null;
                                    _executionError = null;
                                  });
                                  _resetIdempotencyKey();
                                  widget.decisionRepository
                                      .setSelectedBrokerAccount(
                                        rec.id,
                                        accountId,
                                      );
                                },
                                onConnectOrManageBroker: _openBrokerConnections,
                              ),
                              const SizedBox(height: AppSpacing.s16),
                            ],
                            if (selectedAccount != null &&
                                !selectedAccount.supportsOrders) ...[
                              const AppFeedbackBanner(
                                title: 'Broker Account Not Eligible',
                                message: 'The selected broker account does not currently support order execution.',
                                variant: AppFeedbackVariant.error,
                              ),
                              const SizedBox(height: AppSpacing.s16),
                            ],
                            if (!hasEligibleLegs) ...[
                              const AppFeedbackBanner(
                                title: 'No Eligible Legs Available',
                                message: 'This recommendation currently has no eligible legs to place.',
                                variant: AppFeedbackVariant.info,
                              ),
                              const SizedBox(height: AppSpacing.s16),
                            ],
                            if (_executionError != null) ...[
                              AppFeedbackBanner(
                                title: 'Order Placement Error',
                                message: _executionError!,
                                variant: AppFeedbackVariant.error,
                              ),
                              const SizedBox(height: AppSpacing.s16),
                            ],
                            Wrap(
                              spacing: AppSpacing.s12,
                              runSpacing: AppSpacing.s12,
                              children: [
                                AppButton(
                                  text: _isPlacingAll
                                      ? 'Placing Orders...'
                                      : rec.isHybrid
                                      ? 'Review Kite Entry'
                                      : 'Place All',
                                  icon: const Icon(
                                    Icons.playlist_add_check_rounded,
                                  ),
                                  isLoading: _isPlacingAll,
                                  enabled:
                                      !_isPlacingAll &&
                                      !_isCheckingManual &&
                                      widget.orderRepository != null &&
                                      eligibleBroker &&
                                      hasEligibleLegs &&
                                      !requiresVerification,
                                  onPressed: eligibleBroker
                                      ? () => _handlePlaceAllTap(
                                          now,
                                          selectedAccount,
                                          eligibleLegs,
                                        )
                                      : null,
                                ),
                                AppButton(
                                  text: 'Close',
                                  variant: AppButtonVariant.outlined,
                                  icon: const Icon(Icons.close_rounded),
                                  enabled: !_isPlacingAll,
                                  onPressed: _handleCloseTap,
                                ),
                              ],
                            ),
                          ],
                        ),
                      ),
                      if (_manualError != null) ...[
                        const SizedBox(height: AppSpacing.s12),
                        AppFeedbackBanner(
                          title: 'Manual review notice',
                          message: _manualError!,
                          variant: AppFeedbackVariant.warning,
                        ),
                      ],
                      if (manualAccounts.isNotEmpty) ...[
                        const SizedBox(height: AppSpacing.s16),
                        _buildManualReviewCard(manualAccounts),
                      ],
                    ],
                  ],
                ),
              ),
            ),
          );
        },
      ),
    );
  }

  Widget _buildExecutionOutcomeBanner(SimulatedStrategyExecution execution) {
    return switch (execution.status) {
      StrategyExecutionStatus.completed => const AppFeedbackBanner(
        title: 'Execution Completed',
        message: 'All eligible legs in this recommendation execution have been filled by your connected broker.',
        variant: AppFeedbackVariant.success,
      ),
      StrategyExecutionStatus.partiallyExecuted => const AppFeedbackBanner(
        title: 'Partially Executed — Action May Be Needed',
        message: 'Only part of this strategy executed or filled. Inspect per-leg statuses in My Trades carefully before taking further action.',
        variant: AppFeedbackVariant.warning,
      ),
      StrategyExecutionStatus.failed => const AppFeedbackBanner(
        title: 'Execution Failed / Rejected',
        message: 'Broker execution failed or was rejected. Verify actual broker order status in My Trades before retrying.',
        variant: AppFeedbackVariant.error,
      ),
      StrategyExecutionStatus.cancelled => const AppFeedbackBanner(
        title: 'Execution Cancelled',
        message: 'This execution batch was cancelled.',
        variant: AppFeedbackVariant.info,
      ),
      _ => const AppFeedbackBanner(
        title: 'Execution Submitted',
        message: 'Order(s) were sent to your connected broker. Track live fills in My Trades.',
        variant: AppFeedbackVariant.info,
      ),
    };
  }

  String _formatLegEntryRangeValue(RecommendationLegModel leg) {
    final min =
        (leg.entryPriceMin != null &&
            !leg.entryPriceMin!.isNaN &&
            !leg.entryPriceMin!.isInfinite &&
            leg.entryPriceMin! > 0)
        ? leg.entryPriceMin
        : null;
    final max =
        (leg.entryPriceMax != null &&
            !leg.entryPriceMax!.isNaN &&
            !leg.entryPriceMax!.isInfinite &&
            leg.entryPriceMax! > 0)
        ? leg.entryPriceMax
        : null;
    if (min == null && max == null) return 'Not specified';
    if (min != null && max != null) {
      if (min == max) return InrFormatter.formatPoints(min);
      return '${InrFormatter.formatPoints(min)} – ${InrFormatter.formatPoints(max)}';
    }
    return InrFormatter.formatPoints(min ?? max);
  }

  String _formatLegPointValue(double? value) {
    if (value == null || value.isNaN || value.isInfinite || value <= 0) {
      return 'Not specified';
    }
    return InrFormatter.formatPoints(value);
  }
}
