import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../../account/screens/broker_connections_screen.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../../shared/api_parsing.dart';
import '../../shared/broker_boundary.dart';
import '../../trading/data/order_repository.dart';
import '../../trading/models/trading_models.dart';
import '../../trading/widgets/broker_account_selector.dart';
import '../data/recommendation_repository.dart';
import '../data/suggestion_decision_repository.dart';
import '../models/recommendation_models.dart';
import 'suggestion_execution_confirmation_screen.dart';

/// Read-only Suggestion Details screen enforcing the WiseInvestor workflow:
/// 1. User reviews complete researcher-defined strategy & every leg (never editable).
/// 2. User chooses `YES, ACCEPT` (with acceptance confirmation dialog) or `NO, DECLINE`.
/// 3. Accepting never places an order automatically.
/// 4. When accepted & valid (not expired, cancelled, or outdated), user selects an
///    eligible connected broker account and proceeds to [SuggestionExecutionConfirmationScreen].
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
  String? _detailError;

  String? _selectedAccountId;
  bool _hasExplicitSelection = false;
  bool _showClearedNotice = false;
  String? _accountError;

  bool _isReconcilingFailedAttempt = false;
  bool _verifiedPriorFailure = false;
  String? _statusNotice;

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
    widget.brokerRepository?.addListener(_onBrokerRepoChanged);
    _syncBrokerSelection(notifyState: false);
    _fetchDetailIfAvailable();
  }

  @override
  void didUpdateWidget(covariant RecommendationDetailScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.brokerRepository != oldWidget.brokerRepository) {
      oldWidget.brokerRepository?.removeListener(_onBrokerRepoChanged);
      widget.brokerRepository?.addListener(_onBrokerRepoChanged);
      _syncBrokerSelection(notifyState: false);
    }
    if (widget.recommendation.id != oldWidget.recommendation.id) {
      _recommendation = widget.recommendation;
      _verifiedPriorFailure = false;
      _statusNotice = null;
      _selectedAccountId = widget.decisionRepository
          .decisionFor(_recommendation.id)
          ?.selectedBrokerAccountId;
      _hasExplicitSelection = _selectedAccountId != null;
      _syncBrokerSelection(notifyState: false);
      _fetchDetailIfAvailable();
    }
  }

  @override
  void dispose() {
    widget.brokerRepository?.removeListener(_onBrokerRepoChanged);
    super.dispose();
  }

  Future<void> _fetchDetailIfAvailable() async {
    final repo = widget.recommendationRepository;
    if (repo == null || _recommendation.isSimulatedDemo) return;

    setState(() {
      _isLoadingDetail = true;
      _detailError = null;
    });
    try {
      final fetched = await repo.fetchById(_recommendation.id);
      if (!mounted) return;
      setState(() {
        if (fetched != null) {
          _recommendation = fetched;
        }
        _isLoadingDetail = false;
      });
    } catch (error) {
      if (!mounted) return;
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
      allAccounts: repo.accounts,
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
      return;
    }
    if (widget.onOpenAccount != null) {
      Navigator.of(context).pop();
      widget.onOpenAccount!();
    }
  }

  Future<void> _handleAcceptTap(DateTime now) async {
    if (!_recommendation.isActionableAt(now) || _recommendation.isLocked) {
      return;
    }
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Confirm Recommendation Acceptance'),
        content: Text(
          'Accept ${_recommendation.displayTitle} (${_recommendation.recommendationCode} • v${_recommendation.version})?\n\n'
          'Accepting records your intent to proceed and unlocks broker selection & final confirmation. '
          'No order is placed until you confirm on the Final Execution Confirmation screen.',
        ),
        actions: [
          AppButton(
            text: 'Cancel',
            variant: AppButtonVariant.outlined,
            onPressed: () => Navigator.of(dialogContext).pop(false),
          ),
          AppButton(
            text: 'Confirm Acceptance',
            onPressed: () => Navigator.of(dialogContext).pop(true),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;

    final selection = _computeSelectionState();
    await widget.decisionRepository.acceptSuggestion(
      _recommendation,
      brokerAccountId: selection.selectedAccountId,
    );
    if (!mounted) return;
    setState(() {
      _statusNotice =
          'Recommendation accepted (v${_recommendation.version}). No order has been placed yet. Select a connected broker account below to review final execution.';
    });
  }

  Future<void> _handleDeclineTap(DateTime now) async {
    if (!_recommendation.isActionableAt(now) || _recommendation.isLocked) {
      return;
    }
    await widget.decisionRepository.declineSuggestion(_recommendation);
    if (!mounted) return;
    setState(() {
      _statusNotice =
          'Recommendation declined. It remains visible under the Declined filter.';
    });
  }

  Future<void> _verifyFailedAttempt(
    List<SimulatedStrategyExecution> failedExecutions,
  ) async {
    final orderRepo = widget.orderRepository;
    if (orderRepo == null || failedExecutions.isEmpty) return;

    setState(() => _isReconcilingFailedAttempt = true);
    try {
      await orderRepo.reconcileExecution(failedExecutions.first.id);
      if (!mounted) return;
      setState(() {
        _isReconcilingFailedAttempt = false;
        _verifiedPriorFailure = true;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _isReconcilingFailedAttempt = false;
      });
    }
  }

  void _openFinalConfirmation(ConnectedBrokerAccount selectedAccount) {
    final orderRepo = widget.orderRepository;
    if (orderRepo == null) return;

    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => SuggestionExecutionConfirmationScreen(
          recommendation: _recommendation,
          selectedAccount: selectedAccount,
          orderRepository: orderRepo,
          onOpenTrades: widget.onOpenOrders != null
              ? () {
                  if (mounted) Navigator.of(context).pop();
                  widget.onOpenOrders!();
                }
              : null,
        ),
      ),
    );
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

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;
    final now = (widget.clock ?? DateTime.now)();
    final rec = _recommendation;

    final listenables = <Listenable>[
      widget.decisionRepository,
      if (widget.orderRepository != null) widget.orderRepository!,
      if (widget.brokerRepository != null) widget.brokerRepository!,
    ];

    return Scaffold(
      appBar: AppBar(
        title: Text(rec.displayTitle),
      ),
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
          final isAcceptedCurrent =
              widget.decisionRepository.isAcceptedCurrent(rec) &&
              rec.isActionableAt(now) &&
              !rec.isLocked;

          final executionCheck = SuggestionExecutionStatusCheck.evaluate(
            recommendationId: rec.id,
            executions:
                widget.orderRepository?.strategyExecutions ??
                const <SimulatedStrategyExecution>[],
          );

          final selectionState = _computeSelectionState();
          final selectedAccount = selectionState.selectedAccount;
          final eligibleBroker =
              selectedAccount != null &&
              selectedAccount.isUsableForOrders &&
              selectedAccount.supportsOrders;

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
                    if (_statusNotice != null) ...[
                      AppFeedbackBanner(
                        title: 'Recommendation Decision Updated',
                        message: _statusNotice!,
                        variant: AppFeedbackVariant.info,
                        onDismiss: () => setState(() => _statusNotice = null),
                      ),
                      const SizedBox(height: AppSpacing.s16),
                    ],
                    if (isCancelled) ...[
                      AppFeedbackBanner(
                        title: 'Recommendation Cancelled by Research Desk',
                        message: executionCheck.hasBlockingExecution
                            ? 'This recommendation was cancelled by researchers. Your previously submitted execution remains tracked in My Trades, and no new orders can be initiated.'
                            : 'This recommendation was cancelled by researchers. Accepting, declining, or executing it is disabled.',
                        variant: AppFeedbackVariant.error,
                      ),
                      const SizedBox(height: AppSpacing.s16),
                    ] else if (isExpired) ...[
                      AppFeedbackBanner(
                        title: 'Recommendation Expired',
                        message:
                            'The validity window (${rec.entryEnd != null ? InrFormatter.formatTimestamp(rec.entryEnd!) : (rec.expiryDate ?? 'closed')}) has passed. Acceptance and execution are disabled.',
                        variant: AppFeedbackVariant.warning,
                      ),
                      const SizedBox(height: AppSpacing.s16),
                    ] else if (needsRenewedAcceptance) ...[
                      AppFeedbackBanner(
                        title: 'Recommendation Updated by Research Desk',
                        message:
                            'You previously accepted version v${decision?.acceptedVersion ?? 1}, and researchers published updated version v${rec.version}. Review the updated strategy below and accept again before executing.',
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
                            rec.title,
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
                    AppCard(
                      header: const AppSectionHeader(
                        title: 'Researcher-Defined Strategy Parameters',
                        subtitle: 'Read-only parameters published by WiseInvestor researchers',
                      ),
                      child: Column(
                        children: [
                          const AppInfoRow(
                            label: 'Entry, Target & Stop-Loss',
                            value: 'See individual legs',
                          ),
                          if (rec.entryStart != null ||
                              rec.entryEnd != null) ...[
                            const AppDivider(),
                            AppInfoRow(
                              label: 'Entry Window',
                              value:
                                  '${rec.entryStart != null ? InrFormatter.formatTimestamp(rec.entryStart!) : 'Open'} – ${rec.entryEnd != null ? InrFormatter.formatTimestamp(rec.entryEnd!) : 'Ongoing'}',
                            ),
                          ],
                          const AppDivider(),
                          AppInfoRow(
                            label: 'Estimated Capital / Margin',
                            value: rec.estimatedCapital != null
                                ? InrFormatter.format(rec.estimatedCapital!)
                                : 'Not available',
                          ),
                          const AppDivider(),
                          AppInfoRow(
                            label: 'Validity Horizon',
                            value: rec.validity.label,
                          ),
                          const AppDivider(),
                          AppInfoRow(
                            label: 'Risk Profile',
                            value: rec.riskLevel.label,
                          ),
                          if (rec.closedAt != null) ...[
                            const AppDivider(),
                            AppInfoRow(
                              label: 'Closed On',
                              value: InrFormatter.formatDate(rec.closedAt!),
                            ),
                          ],
                        ],
                      ),
                    ),
                    if (rec.rationale.isNotEmpty ||
                        (rec.riskNotes != null &&
                            rec.riskNotes!.isNotEmpty)) ...[
                      const SizedBox(height: AppSpacing.s16),
                      AppCard(
                        header: const AppSectionHeader(
                          title: 'Research Rationale & Risk Disclosures',
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            if (rec.rationale.isNotEmpty)
                              Text(
                                rec.rationale,
                                style: theme.textTheme.bodyMedium?.copyWith(
                                  color: palette.textPrimary,
                                ),
                              ),
                            if (rec.riskNotes != null &&
                                rec.riskNotes!.isNotEmpty) ...[
                              const SizedBox(height: AppSpacing.s12),
                              Container(
                                width: double.infinity,
                                padding: const EdgeInsets.all(AppSpacing.s12),
                                decoration: BoxDecoration(
                                  color: palette.surfaceSubtle,
                                  borderRadius: AppRadius.mediumAll,
                                  border: Border.all(color: palette.border),
                                ),
                                child: Text(
                                  'Risk note: ${rec.riskNotes!}',
                                  style: theme.textTheme.bodySmall?.copyWith(
                                    color: palette.textSecondary,
                                  ),
                                ),
                              ),
                            ],
                          ],
                        ),
                      ),
                    ],
                    const SizedBox(height: AppSpacing.s16),
                    AppCard(
                      header: AppSectionHeader(
                        title: 'Strategy Legs (${rec.resolvedLegCount})',
                        subtitle: 'Complete researcher-defined legs (parameters cannot be edited)',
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
                                final entryRangeText = _formatLegEntryRange(
                                  leg,
                                );
                                final pointLevelsText = _formatLegPointLevels(
                                  leg,
                                );

                                return Padding(
                                  padding: const EdgeInsets.symmetric(
                                    vertical: AppSpacing.s12,
                                  ),
                                  child: Row(
                                    crossAxisAlignment:
                                        CrossAxisAlignment.start,
                                    children: [
                                      AppStatusBadge(
                                        label: leg.transactionType,
                                        variant: leg.transactionType == 'BUY'
                                            ? AppStatusVariant.success
                                            : AppStatusVariant.danger,
                                      ),
                                      const SizedBox(width: AppSpacing.s12),
                                      Expanded(
                                        child: Column(
                                          crossAxisAlignment:
                                              CrossAxisAlignment.start,
                                          children: [
                                            Text(
                                              'Leg #${leg.legNumber}: ${leg.tradingSymbol}',
                                              style: theme.textTheme.bodyMedium
                                                  ?.copyWith(
                                                    color: palette.textPrimary,
                                                    fontWeight: FontWeight.w600,
                                                  ),
                                            ),
                                            const SizedBox(height: 2),
                                            Text(
                                              '${leg.exchangeCode} • ${leg.productType} • Qty ${leg.recommendedQuantity} ${leg.quantityType.toLowerCase()} (Lot ${leg.lotSize})'
                                              '${leg.optionType != null ? ' • ${leg.optionType} ${leg.strikePrice?.toStringAsFixed(0) ?? ''}' : ''}'
                                              '${leg.expiryDate != null ? ' • Exp ${leg.expiryDate}' : ''}',
                                              style: theme.textTheme.bodySmall
                                                  ?.copyWith(
                                                    color:
                                                        palette.textSecondary,
                                                  ),
                                            ),
                                            if (entryRangeText != null) ...[
                                              const SizedBox(height: 2),
                                              Text(
                                                entryRangeText,
                                                style:
                                                    AppTypography.financialNumber(
                                                      fontSize: 12,
                                                      fontWeight:
                                                          FontWeight.w500,
                                                      color:
                                                          palette.textSecondary,
                                                    ),
                                              ),
                                            ],
                                            if (pointLevelsText != null) ...[
                                              const SizedBox(height: 2),
                                              Text(
                                                pointLevelsText,
                                                style:
                                                    AppTypography.financialNumber(
                                                      fontSize: 12,
                                                      fontWeight:
                                                          FontWeight.w600,
                                                      color:
                                                          palette.textPrimary,
                                                    ),
                                              ),
                                            ],
                                            if (leg.notes.isNotEmpty) ...[
                                              const SizedBox(height: 2),
                                              Text(
                                                leg.notes,
                                                style: theme
                                                    .textTheme
                                                    .labelSmall
                                                    ?.copyWith(
                                                      color: palette.textMuted,
                                                    ),
                                              ),
                                            ],
                                          ],
                                        ),
                                      ),
                                      AppStatusBadge(
                                        label: resolvedLegStatus.label,
                                        variant: _legStatusVariant(
                                          resolvedLegStatus,
                                        ),
                                        icon: Icon(
                                          _legStatusIcon(resolvedLegStatus),
                                        ),
                                      ),
                                    ],
                                  ),
                                );
                              },
                            ),
                    ),
                    const SizedBox(height: AppSpacing.s16),
                    if (executionCheck.hasBlockingExecution) ...[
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
                            if (widget.onOpenOrders != null) ...[
                              const SizedBox(height: AppSpacing.s12),
                              AppButton(
                                text: 'View in My Trades',
                                variant: AppButtonVariant.outlined,
                                onPressed: () {
                                  Navigator.of(context).pop();
                                  widget.onOpenOrders!();
                                },
                              ),
                            ],
                          ],
                        ),
                      ),
                    ] else if (!rec.isActionableAt(now) || rec.isLocked) ...[
                      AppFeedbackBanner(
                        title:
                            'No Decision Available (${effectiveState.label})',
                        message:
                            'This recommendation is ${effectiveState.label.toLowerCase()} and cannot be accepted or executed.',
                        variant: AppFeedbackVariant.info,
                      ),
                    ] else if (!isAcceptedCurrent) ...[
                      AppCard(
                        header: const AppSectionHeader(
                          title: 'Your Decision',
                          subtitle: 'Review the complete strategy above before accepting or declining',
                        ),
                        child: Wrap(
                          spacing: AppSpacing.s12,
                          runSpacing: AppSpacing.s12,
                          children: [
                            AppButton(
                              text: needsRenewedAcceptance
                                  ? 'YES, ACCEPT UPDATED v${rec.version}'
                                  : 'YES, ACCEPT',
                              icon: const Icon(Icons.check_circle_outline),
                              onPressed: () => _handleAcceptTap(now),
                            ),
                            AppButton(
                              text: 'NO, DECLINE',
                              variant: AppButtonVariant.outlined,
                              icon: const Icon(Icons.close_rounded),
                              onPressed: () => _handleDeclineTap(now),
                            ),
                          ],
                        ),
                      ),
                    ] else ...[
                      AppCard(
                        header: AppSectionHeader(
                          title: 'Accepted — Select Broker & Confirm Execution',
                          subtitle:
                              'Accepted version v${rec.version}. Choose an eligible connected broker account to review final confirmation.',
                          trailing: const AppStatusBadge(
                            label: 'Accepted',
                            variant: AppStatusVariant.success,
                          ),
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            if (executionCheck.requiresFailureVerification &&
                                !_verifiedPriorFailure) ...[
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
                                  });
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
                            Wrap(
                              spacing: AppSpacing.s12,
                              runSpacing: AppSpacing.s12,
                              children: [
                                AppButton(
                                  text: 'Review Final Confirmation',
                                  icon: const Icon(Icons.fact_check_outlined),
                                  enabled:
                                      widget.orderRepository != null &&
                                      eligibleBroker &&
                                      (!executionCheck
                                              .requiresFailureVerification ||
                                          _verifiedPriorFailure),
                                  onPressed: eligibleBroker
                                      ? () => _openFinalConfirmation(
                                          selectedAccount,
                                        )
                                      : null,
                                ),
                                AppButton(
                                  text: 'NO, DECLINE',
                                  variant: AppButtonVariant.outlined,
                                  onPressed: () => _handleDeclineTap(now),
                                ),
                              ],
                            ),
                          ],
                        ),
                      ),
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

  String? _formatLegEntryRange(RecommendationLegModel leg) {
    final min = leg.entryPriceMin;
    final max = leg.entryPriceMax;
    if (min == null && max == null) return null;
    if (min != null && max != null) {
      return 'Entry Range: ${InrFormatter.format(min)} – ${InrFormatter.format(max)}';
    }
    return 'Entry: ${InrFormatter.format((min ?? max)!)}';
  }

  String? _formatLegPointLevels(RecommendationLegModel leg) {
    final parts = <String>[
      if (leg.targetPrice != null)
        'Target Point: ${InrFormatter.formatPoints(leg.targetPrice)}',
      if (leg.stopLossPrice != null)
        'Stop-Loss Point: ${InrFormatter.formatPoints(leg.stopLossPrice)}',
    ];
    if (parts.isEmpty) return null;
    return parts.join(' • ');
  }
}
