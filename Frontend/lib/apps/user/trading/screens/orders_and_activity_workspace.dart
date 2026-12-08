import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_semantic_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../../shared/broker_boundary.dart';
import '../data/api_order_repository.dart';
import '../data/order_repository.dart';
import '../models/trading_models.dart';

/// Filter tabs for the `My Trades` workspace (Section 12).
enum ActivityWorkspaceTab {
  all('All'),
  active('Active'),
  completed('Completed'),
  failedRejected('Failed / Rejected'),
  tradeHistory('Trade History');

  const ActivityWorkspaceTab(this.label);

  final String label;
}

enum OrderDateFilter {
  all('All Dates'),
  today('Today'),
  last7Days('Last 7 Days'),
  last30Days('Last 30 Days');

  const OrderDateFilter(this.label);

  final String label;
}

/// `My Trades` workspace showing strictly actual executions, broker orders,
/// per-leg statuses, executed fills, and actual P&L where available.
///
/// Accepted-but-unsubmitted suggestions never appear here.
class OrdersAndActivityWorkspace extends StatefulWidget {
  const OrdersAndActivityWorkspace({
    super.key,
    required this.orderRepository,
    this.brokerRepository,
    this.initialTab = ActivityWorkspaceTab.all,
    this.onOpenSuggestion,
    this.clock,
  });

  final OrderRepository orderRepository;
  final BrokerConnectionRepository? brokerRepository;
  final ActivityWorkspaceTab initialTab;
  final ValueChanged<int>? onOpenSuggestion;
  final DateTime Function()? clock;

  @override
  State<OrdersAndActivityWorkspace> createState() =>
      _OrdersAndActivityWorkspaceState();
}

class _OrdersAndActivityWorkspaceState
    extends State<OrdersAndActivityWorkspace> {
  final TextEditingController _searchController = TextEditingController();

  late ActivityWorkspaceTab _activeTab;
  String _query = '';
  OrderDateFilter _dateFilter = OrderDateFilter.all;

  @override
  void initState() {
    super.initState();
    _activeTab = widget.initialTab;
    if (!widget.orderRepository.isSimulatedMode &&
        widget.orderRepository is ApiOrderRepository) {
      final apiRepo = widget.orderRepository as ApiOrderRepository;
      if (!apiRepo.hasLoaded && !apiRepo.isLoading) {
        apiRepo.refresh();
      }
    }
  }

  @override
  void didUpdateWidget(covariant OrdersAndActivityWorkspace oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.initialTab != oldWidget.initialTab) {
      _activeTab = widget.initialTab;
    }
  }

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  bool _matchesDateFilter(DateTime timestamp, DateTime now) {
    final startOfToday = DateTime(now.year, now.month, now.day);
    return switch (_dateFilter) {
      OrderDateFilter.all => true,
      OrderDateFilter.today => !timestamp.isBefore(startOfToday),
      OrderDateFilter.last7Days => !timestamp.isBefore(
        startOfToday.subtract(const Duration(days: 7)),
      ),
      OrderDateFilter.last30Days => !timestamp.isBefore(
        startOfToday.subtract(const Duration(days: 30)),
      ),
    };
  }

  String _formatDateTime(DateTime dt) {
    final hour = dt.hour.toString().padLeft(2, '0');
    final min = dt.minute.toString().padLeft(2, '0');
    return '${InrFormatter.formatDate(dt)}, $hour:$min';
  }

  String _resolveBrokerLabel({
    String? accountId,
    String? fallbackLabel,
    String? fallbackBrokerName,
  }) {
    if (accountId != null && widget.brokerRepository != null) {
      final acct = widget.brokerRepository!.findById(accountId);
      if (acct != null) return acct.displayLabel;
    }
    if (fallbackLabel != null && fallbackLabel.trim().isNotEmpty) {
      return fallbackLabel;
    }
    if (fallbackBrokerName != null && fallbackBrokerName.trim().isNotEmpty) {
      return fallbackBrokerName;
    }
    if (accountId != null && accountId.trim().isNotEmpty) {
      return 'Broker Account #$accountId';
    }
    return 'Not specified';
  }

  bool _executionMatchesTab(SimulatedStrategyExecution exec) {
    return switch (_activeTab) {
      ActivityWorkspaceTab.all => true,
      ActivityWorkspaceTab.active =>
        exec.status == StrategyExecutionStatus.pending ||
            exec.status == StrategyExecutionStatus.submitted ||
            exec.status == StrategyExecutionStatus.partiallyExecuted,
      ActivityWorkspaceTab.completed =>
        exec.status == StrategyExecutionStatus.completed,
      ActivityWorkspaceTab.failedRejected =>
        exec.status == StrategyExecutionStatus.failed ||
            exec.status == StrategyExecutionStatus.cancelled ||
            exec.legs.any((leg) => leg.status == StrategyLegStatus.rejected),
      ActivityWorkspaceTab.tradeHistory => true,
    };
  }

  bool _orderMatchesTab(SimulatedOrderRecord order) {
    return switch (_activeTab) {
      ActivityWorkspaceTab.all => true,
      ActivityWorkspaceTab.active =>
        order.status == OrderStatus.pending ||
            order.status == OrderStatus.open ||
            order.status == OrderStatus.partiallyFilled,
      ActivityWorkspaceTab.completed => order.status == OrderStatus.executed,
      ActivityWorkspaceTab.failedRejected =>
        order.status == OrderStatus.rejected ||
            order.status == OrderStatus.cancelled,
      ActivityWorkspaceTab.tradeHistory => true,
    };
  }

  AppStatusVariant _orderStatusVariant(OrderStatus status) {
    return switch (status) {
      OrderStatus.executed => AppStatusVariant.success,
      OrderStatus.open ||
      OrderStatus.pending ||
      OrderStatus.partiallyFilled => AppStatusVariant.info,
      OrderStatus.rejected => AppStatusVariant.danger,
      OrderStatus.cancelled => AppStatusVariant.neutral,
    };
  }

  AppStatusVariant _strategyStatusVariant(StrategyExecutionStatus status) {
    return switch (status) {
      StrategyExecutionStatus.completed => AppStatusVariant.success,
      StrategyExecutionStatus.submitted ||
      StrategyExecutionStatus.pending ||
      StrategyExecutionStatus.partiallyExecuted => AppStatusVariant.info,
      StrategyExecutionStatus.failed => AppStatusVariant.danger,
      StrategyExecutionStatus.cancelled => AppStatusVariant.neutral,
    };
  }

  AppStatusVariant _legStatusVariant(StrategyLegStatus status) {
    return switch (status) {
      StrategyLegStatus.filled => AppStatusVariant.success,
      StrategyLegStatus.open ||
      StrategyLegStatus.pending ||
      StrategyLegStatus.partiallyFilled => AppStatusVariant.info,
      StrategyLegStatus.rejected => AppStatusVariant.danger,
      StrategyLegStatus.cancelled => AppStatusVariant.neutral,
    };
  }

  Future<void> _showOrderDetailsDialog(
    BuildContext context,
    SimulatedOrderRecord initialOrder,
  ) async {
    await showDialog<void>(
      context: context,
      builder: (dialogContext) {
        return ListenableBuilder(
          listenable: widget.orderRepository,
          builder: (context, _) {
            final current = widget.orderRepository.orders.firstWhere(
              (o) => o.id == initialOrder.id,
              orElse: () => initialOrder,
            );
            final isDemoItem =
                widget.orderRepository.isSimulatedMode || current.isDemo;
            final dialogWidth = (MediaQuery.sizeOf(context).width - 80).clamp(
              240.0,
              480.0,
            );
            return AlertDialog(
              title: Text('Order ${current.orderReference}'),
              content: SizedBox(
                width: dialogWidth,
                child: SingleChildScrollView(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Wrap(
                        spacing: AppSpacing.s8,
                        runSpacing: AppSpacing.s8,
                        children: [
                          if (isDemoItem)
                            const AppStatusBadge(
                              label: 'Simulated',
                              variant: AppStatusVariant.warning,
                            ),
                          AppStatusBadge(
                            label: current.status.label,
                            variant: _orderStatusVariant(current.status),
                          ),
                        ],
                      ),
                      const SizedBox(height: AppSpacing.s12),
                      AppInfoRow(
                        label: 'Instrument',
                        value:
                            '${current.tradingSymbol} (${current.exchangeCode})',
                      ),
                      const AppDivider(),
                      AppInfoRow(
                        label: 'Broker Account',
                        value: _resolveBrokerLabel(
                          accountId: current.brokerAccountId,
                          fallbackLabel: current.brokerAccountLabel,
                          fallbackBrokerName: current.brokerName,
                        ),
                      ),
                      const AppDivider(),
                      AppInfoRow(
                        label: 'Direction & Product',
                        value:
                            '${current.side.label} • ${current.productType.code}',
                      ),
                      const AppDivider(),
                      AppInfoRow(
                        label: 'Order Type',
                        value: current.orderType.label,
                      ),
                      const AppDivider(),
                      AppInfoRow(
                        label: 'Quantity (Filled / Requested)',
                        value:
                            '${current.executedQuantity} / ${current.quantity}',
                      ),
                      if (current.orderPrice != null) ...[
                        const AppDivider(),
                        AppInfoRow(
                          label: 'Limit Price',
                          value: InrFormatter.format(current.orderPrice!),
                        ),
                      ],
                      if (current.triggerPrice != null) ...[
                        const AppDivider(),
                        AppInfoRow(
                          label: 'Trigger Price',
                          value: InrFormatter.format(current.triggerPrice!),
                        ),
                      ],
                      if (current.averageExecutionPrice > 0) ...[
                        const AppDivider(),
                        AppInfoRow(
                          label: 'Avg. Fill Price',
                          value: InrFormatter.format(
                            current.averageExecutionPrice,
                          ),
                        ),
                      ],
                      if (current.estimatedCharges.totalCharges > 0) ...[
                        const AppDivider(),
                        AppInfoRow(
                          label: 'Charges',
                          value: InrFormatter.format(
                            current.estimatedCharges.totalCharges,
                          ),
                        ),
                      ],
                      const AppDivider(),
                      AppInfoRow(
                        label: 'Submitted At',
                        value: _formatDateTime(current.submittedAt),
                      ),
                      const AppDivider(),
                      AppInfoRow(
                        label: 'Last Updated',
                        value: _formatDateTime(current.updatedAt),
                      ),
                      if (current.rejectionReason.isNotEmpty) ...[
                        const SizedBox(height: AppSpacing.s12),
                        AppFeedbackBanner(
                          title: 'Rejection / Failure Reason',
                          message: current.rejectionReason,
                          variant: AppFeedbackVariant.error,
                        ),
                      ],
                    ],
                  ),
                ),
              ),
              actions: [
                if (current.canCancel)
                  AppButton(
                    text: 'Cancel Order',
                    variant: AppButtonVariant.outlined,
                    enabled: !widget.orderRepository.isLoading,
                    onPressed: () {
                      widget.orderRepository.cancelOrderAsync(current.id);
                    },
                  ),
                AppButton(
                  text: 'Close',
                  variant: AppButtonVariant.outlined,
                  onPressed: () => Navigator.of(dialogContext).pop(),
                ),
              ],
            );
          },
        );
      },
    );
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;
    final now = (widget.clock ?? DateTime.now)();
    final isSimulated = widget.orderRepository.isSimulatedMode;

    return ListenableBuilder(
      listenable: widget.orderRepository,
      builder: (context, _) {
        final showExecutions = _activeTab != ActivityWorkspaceTab.tradeHistory;
        final showOrders = _activeTab != ActivityWorkspaceTab.tradeHistory;
        final showTrades =
            _activeTab == ActivityWorkspaceTab.all ||
            _activeTab == ActivityWorkspaceTab.completed ||
            _activeTab == ActivityWorkspaceTab.tradeHistory;

        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            AppCard(
              padding: const EdgeInsets.symmetric(
                horizontal: AppSpacing.s12,
                vertical: AppSpacing.s8,
              ),
              child: LayoutBuilder(
                builder: (context, constraints) {
                  final titleBlock = Wrap(
                    spacing: AppSpacing.s8,
                    runSpacing: AppSpacing.s4,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: [
                      Text(
                        'My Trades',
                        style: theme.textTheme.titleSmall?.copyWith(
                          color: palette.textPrimary,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                      AppStatusBadge(
                        label: isSimulated ? 'Simulated' : 'Live',
                        variant: isSimulated
                            ? AppStatusVariant.warning
                            : AppStatusVariant.success,
                      ),
                      Text(
                        '${widget.orderRepository.strategyExecutions.length} executions · ${widget.orderRepository.orders.length} orders',
                        style: theme.textTheme.labelSmall?.copyWith(
                          color: palette.textSecondary,
                        ),
                      ),
                    ],
                  );
                  final refreshButton = AppButton(
                    text: 'Refresh',
                    variant: AppButtonVariant.outlined,
                    size: AppButtonSize.small,
                    icon: const Icon(Icons.refresh_rounded),
                    isLoading: widget.orderRepository.isLoading,
                    onPressed: widget.orderRepository.isLoading
                        ? null
                        : () => widget.orderRepository.refresh(),
                  );

                  if (constraints.maxWidth < 340) {
                    return Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        titleBlock,
                        const SizedBox(height: AppSpacing.s8),
                        Align(
                          alignment: Alignment.centerRight,
                          child: refreshButton,
                        ),
                      ],
                    );
                  }

                  return Row(
                    children: [
                      Expanded(child: titleBlock),
                      const SizedBox(width: AppSpacing.s12),
                      refreshButton,
                    ],
                  );
                },
              ),
            ),
            if (widget.orderRepository.isLoading) ...[
              const SizedBox(height: AppSpacing.s12),
              const LinearProgressIndicator(),
            ],
            if (widget.orderRepository.errorMessage != null) ...[
              const SizedBox(height: AppSpacing.s12),
              AppFeedbackBanner(
                title: 'Trades Sync Notice',
                message: widget.orderRepository.errorMessage!,
                variant: AppFeedbackVariant.warning,
                action: AppButton(
                  text: 'Retry',
                  variant: AppButtonVariant.outlined,
                  size: AppButtonSize.small,
                  onPressed: () => widget.orderRepository.refresh(),
                ),
                onDismiss: widget.orderRepository.clearError,
              ),
            ],
            const SizedBox(height: AppSpacing.s16),
            AppCard(
              padding: const EdgeInsets.all(AppSpacing.s12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Wrap(
                    spacing: AppSpacing.s8,
                    runSpacing: AppSpacing.s8,
                    children: [
                      for (final tab in ActivityWorkspaceTab.values)
                        _FilterChipPill(
                          label: tab.label,
                          selected: _activeTab == tab,
                          semanticsLabel: 'Filter My Trades by ${tab.label}',
                          onTap: () => setState(() => _activeTab = tab),
                        ),
                    ],
                  ),
                  const SizedBox(height: AppSpacing.s12),
                  AppSearchTextField(
                    controller: _searchController,
                    hintText: 'Search by symbol, recommendation code, or execution code...',
                    semanticsLabel: 'Search My Trades',
                    onChanged: (v) => setState(() => _query = v),
                    onCleared: () => setState(() => _query = ''),
                  ),
                  const SizedBox(height: AppSpacing.s8),
                  Wrap(
                    spacing: AppSpacing.s8,
                    runSpacing: AppSpacing.s8,
                    children: [
                      for (final df in OrderDateFilter.values)
                        _FilterChipPill(
                          label: df.label,
                          selected: _dateFilter == df,
                          semanticsLabel: 'Filter by ${df.label}',
                          onTap: () => setState(() => _dateFilter = df),
                        ),
                    ],
                  ),
                ],
              ),
            ),
            if (showExecutions) ...[
              const SizedBox(height: AppSpacing.s16),
              _buildExecutionsSection(
                context,
                palette: palette,
                now: now,
                isSimulated: isSimulated,
              ),
            ],
            if (showOrders) ...[
              const SizedBox(height: AppSpacing.s16),
              _buildOrdersSection(
                context,
                palette: palette,
                now: now,
                isSimulated: isSimulated,
              ),
            ],
            if (showTrades) ...[
              const SizedBox(height: AppSpacing.s16),
              _buildTradesSection(
                context,
                palette: palette,
                now: now,
                isSimulated: isSimulated,
              ),
            ],
          ],
        );
      },
    );
  }

  Widget _buildExecutionsSection(
    BuildContext context, {
    required AppColorPalette palette,
    required DateTime now,
    required bool isSimulated,
  }) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final semantic = isDark ? AppSemanticColors.dark : AppSemanticColors.light;
    final query = _query.trim().toLowerCase();

    final filtered = widget.orderRepository.strategyExecutions
        .where((exec) {
          if (!_executionMatchesTab(exec)) return false;
          if (!_matchesDateFilter(exec.initiatedAt, now)) return false;
          if (query.isEmpty) return true;
          return exec.executionCode.toLowerCase().contains(query) ||
              exec.strategyName.toLowerCase().contains(query) ||
              exec.underlyingSymbol.toLowerCase().contains(query) ||
              (exec.recommendationCode ?? '').toLowerCase().contains(query);
        })
        .toList(growable: false);

    TextStyle? columnHeaderStyle() => theme.textTheme.labelSmall?.copyWith(
      color: palette.textMuted,
      fontWeight: FontWeight.w600,
    );

    Widget headerRow() => Padding(
      padding: const EdgeInsets.fromLTRB(
        AppSpacing.s12,
        AppSpacing.s4,
        AppSpacing.s40 + AppSpacing.s8,
        AppSpacing.s8,
      ),
      child: Row(
        children: [
          Expanded(flex: 3, child: Text('Instrument', style: columnHeaderStyle())),
          Expanded(flex: 2, child: Text('Side / filled', style: columnHeaderStyle())),
          Expanded(flex: 3, child: Text('Status', style: columnHeaderStyle())),
          Expanded(flex: 2, child: Text('Average price', style: columnHeaderStyle())),
          Expanded(
            flex: 2,
            child: Text('Actual P&L', textAlign: TextAlign.end, style: columnHeaderStyle()),
          ),
        ],
      ),
    );

    Widget buildExecutionRow(
      SimulatedStrategyExecution exec, {
      required bool isDesktopTable,
    }) {
      final brokerDisplay = _resolveBrokerLabel(
        accountId: exec.brokerAccountId,
        fallbackLabel: exec.brokerAccountLabel,
        fallbackBrokerName: exec.brokerName,
      );
      final requestedQuantity = exec.legs.fold<int>(
        0,
        (total, leg) => total + leg.requestedQuantity,
      );
      final filledQuantity = exec.legs.fold<int>(
        0,
        (total, leg) => total + leg.filledQuantity,
      );
      final pricedFills = exec.legs.where(
        (leg) => leg.filledQuantity > 0 && leg.averageFillPrice > 0,
      );
      final pricedQuantity = pricedFills.fold<int>(
        0,
        (total, leg) => total + leg.filledQuantity,
      );
      final averagePrice = pricedQuantity == 0
          ? null
          : pricedFills.fold<double>(
                0,
                (total, leg) =>
                    total + leg.averageFillPrice * leg.filledQuantity,
              ) /
              pricedQuantity;
      final sides = exec.legs.map((leg) => leg.side).toSet();
      final sideLabel = sides.isEmpty
          ? '—'
          : sides.length == 1
          ? sides.first.code
          : 'BUY / SELL';
      final pnl = exec.actualNetPnl;
      final pnlColor = pnl == null
          ? palette.textSecondary
          : pnl >= 0
          ? semantic.positive
          : semantic.negative;

      Widget pnlValue({required bool compact}) => Text(
        pnl == null ? '—' : InrFormatter.format(pnl, signed: true),
        maxLines: 1,
        overflow: TextOverflow.ellipsis,
        textAlign: compact ? TextAlign.end : TextAlign.start,
        style: AppTypography.financialNumber(
          fontSize: 13,
          fontWeight: FontWeight.w700,
          color: pnlColor,
        ),
      );

      final trimmedDescription = exec.description.trim();
      final showDescription = trimmedDescription.isNotEmpty &&
          trimmedDescription.toLowerCase() !=
              exec.strategyName.trim().toLowerCase() &&
          !trimmedDescription.startsWith('Execution mode:');

      Widget buildLegRow(StrategyOrderLegRecord leg) {
        final summaryText =
            'Filled ${leg.filledQuantity}/${leg.requestedQuantity}'
            '${leg.averageFillPrice > 0 ? ' @ ${InrFormatter.format(leg.averageFillPrice)}' : (leg.limitPrice != null ? ' · Limit ${InrFormatter.format(leg.limitPrice!)}' : '')}'
            '${leg.remarks == null || leg.remarks!.isEmpty ? '' : ' · ${leg.remarks}'}';
        final sideBadge = AppStatusBadge(
          label: leg.side.code,
          variant: leg.side == TradeSide.buy
              ? AppStatusVariant.success
              : AppStatusVariant.danger,
        );
        final statusBadge = AppStatusBadge(
          label: leg.status.label,
          variant: _legStatusVariant(leg.status),
        );
        final cancelBtn =
            (leg.status.isCancellable && leg.linkedOrderId.isNotEmpty)
            ? AppButton(
                text: 'Cancel Leg',
                variant: AppButtonVariant.outlined,
                size: AppButtonSize.small,
                enabled: !widget.orderRepository.isLoading,
                onPressed: () =>
                    widget.orderRepository.cancelOrderAsync(leg.linkedOrderId),
              )
            : null;

        return LayoutBuilder(
          builder: (context, constraints) {
            if (constraints.maxWidth < 580) {
              return Container(
                width: double.infinity,
                margin: const EdgeInsets.symmetric(vertical: AppSpacing.s4),
                padding: const EdgeInsets.all(AppSpacing.s8),
                decoration: BoxDecoration(
                  color: palette.surfaceSubtle,
                  borderRadius: AppRadius.smallAll,
                  border: Border.all(color: palette.border),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      crossAxisAlignment: CrossAxisAlignment.center,
                      children: [
                        sideBadge,
                        const SizedBox(width: AppSpacing.s8),
                        Expanded(
                          child: Text(
                            'Leg #${leg.legNumber}: ${leg.tradingSymbol}',
                            style: theme.textTheme.labelMedium?.copyWith(
                              color: palette.textPrimary,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: AppSpacing.s4),
                    Text(
                      summaryText,
                      style: theme.textTheme.labelSmall?.copyWith(
                        color: palette.textSecondary,
                      ),
                    ),
                    const SizedBox(height: AppSpacing.s8),
                    Wrap(
                      spacing: AppSpacing.s8,
                      runSpacing: AppSpacing.s8,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: [
                        statusBadge,
                        ?cancelBtn,
                      ],
                    ),
                  ],
                ),
              );
            }

            return Padding(
              padding: const EdgeInsets.symmetric(vertical: AppSpacing.s4),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.center,
                children: [
                  sideBadge,
                  const SizedBox(width: AppSpacing.s8),
                  Expanded(
                    child: Text(
                      'Leg #${leg.legNumber}: ${leg.tradingSymbol} · $summaryText',
                      style: theme.textTheme.labelSmall?.copyWith(
                        color: palette.textSecondary,
                      ),
                    ),
                  ),
                  const SizedBox(width: AppSpacing.s8),
                  Flexible(
                    child: Wrap(
                      spacing: AppSpacing.s8,
                      runSpacing: AppSpacing.s4,
                      alignment: WrapAlignment.end,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: [
                        statusBadge,
                        ?cancelBtn,
                      ],
                    ),
                  ),
                ],
              ),
            );
          },
        );
      }

      Widget executionDetails() {
        final details = <Widget>[
          AppInfoRow(label: 'Execution ID', value: exec.executionCode),
          if (brokerDisplay != 'Not specified')
            AppInfoRow(label: 'Broker / account', value: brokerDisplay),
          if (exec.recommendationCode != null)
            AppInfoRow(
              label: 'Recommendation',
              value: '${exec.recommendationCode}'
                  '${exec.recommendationVersion == null ? '' : ' · v${exec.recommendationVersion}'}',
            ),
          if (exec.expiryDate.isNotEmpty)
            AppInfoRow(label: 'Expiry', value: exec.expiryDate),
          AppInfoRow(
            label: 'Initiated',
            value: _formatDateTime(exec.initiatedAt),
          ),
          if (exec.completedAt != null)
            AppInfoRow(
              label: 'Completed',
              value: _formatDateTime(exec.completedAt!),
            ),
          if (showDescription)
            Padding(
              padding: const EdgeInsets.only(top: AppSpacing.s8),
              child: Text(
                trimmedDescription,
                style: theme.textTheme.bodySmall?.copyWith(
                  color: palette.textSecondary,
                ),
              ),
            ),
          if (exec.remarks != null && exec.remarks!.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: AppSpacing.s8),
              child: Text(
                exec.remarks!,
                style: theme.textTheme.bodySmall?.copyWith(
                  color: exec.status == StrategyExecutionStatus.failed
                      ? semantic.negative
                      : palette.textSecondary,
                ),
              ),
            ),
          if (exec.legs.isNotEmpty) ...[
            const SizedBox(height: AppSpacing.s8),
            for (final leg in exec.legs) buildLegRow(leg),
          ],
          const SizedBox(height: AppSpacing.s8),
          Wrap(
            spacing: AppSpacing.s8,
            runSpacing: AppSpacing.s4,
            children: [
              if (exec.recommendationId != null &&
                  widget.onOpenSuggestion != null)
                AppButton(
                  text: 'Open Recommendation',
                  variant: AppButtonVariant.text,
                  size: AppButtonSize.small,
                  onPressed: () =>
                      widget.onOpenSuggestion!(exec.recommendationId!),
                ),
              if (!isSimulated && !exec.isDemo)
                AppButton(
                  text: 'Reconcile Status',
                  variant: AppButtonVariant.outlined,
                  size: AppButtonSize.small,
                  enabled: !widget.orderRepository.isLoading,
                  onPressed: () =>
                      widget.orderRepository.reconcileExecution(exec.id),
                ),
            ],
          ),
        ];

        return Padding(
          padding: const EdgeInsets.fromLTRB(
            AppSpacing.s12,
            0,
            AppSpacing.s12,
            AppSpacing.s12,
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const AppDivider(),
              const SizedBox(height: AppSpacing.s8),
              for (final detail in details) detail,
            ],
          ),
        );
      }

      return ExpansionTile(
        key: ValueKey('execution-${exec.id}'),
        tilePadding: const EdgeInsets.symmetric(
          horizontal: AppSpacing.s12,
          vertical: AppSpacing.s4,
        ),
        childrenPadding: EdgeInsets.zero,
        expandedAlignment: Alignment.centerLeft,
        title: isDesktopTable
            ? Row(
                children: [
                  Expanded(
                    flex: 3,
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          exec.underlyingSymbol,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: theme.textTheme.bodyMedium?.copyWith(
                            color: palette.textPrimary,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                        Text(
                          exec.strategyName,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: theme.textTheme.labelSmall?.copyWith(
                            color: palette.textSecondary,
                          ),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(width: AppSpacing.s8),
                  Expanded(
                    flex: 2,
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        AppStatusBadge(
                          label: sideLabel,
                          variant: sideLabel == 'SELL'
                              ? AppStatusVariant.danger
                              : AppStatusVariant.success,
                        ),
                        const SizedBox(height: AppSpacing.s4),
                        Text(
                          'Filled $filledQuantity / $requestedQuantity',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: theme.textTheme.labelSmall?.copyWith(
                            color: palette.textSecondary,
                          ),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(width: AppSpacing.s8),
                  Expanded(
                    flex: 3,
                    child: Align(
                      alignment: Alignment.centerLeft,
                      child: AppStatusBadge(
                        label: exec.status.label,
                        variant: _strategyStatusVariant(exec.status),
                      ),
                    ),
                  ),
                  const SizedBox(width: AppSpacing.s8),
                  Expanded(
                    flex: 2,
                    child: Text(
                      averagePrice == null
                          ? '—'
                          : InrFormatter.format(averagePrice),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: AppTypography.financialNumber(
                        fontSize: 13,
                        fontWeight: FontWeight.w600,
                        color: palette.textPrimary,
                      ),
                    ),
                  ),
                  const SizedBox(width: AppSpacing.s8),
                  Expanded(
                    flex: 2,
                    child: pnlValue(compact: true),
                  ),
                ],
              )
            : Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(
                    exec.underlyingSymbol,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: theme.textTheme.bodyMedium?.copyWith(
                      color: palette.textPrimary,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  const SizedBox(height: AppSpacing.s4),
                  Wrap(
                    spacing: AppSpacing.s4,
                    runSpacing: AppSpacing.s4,
                    children: [
                      AppStatusBadge(
                        label: sideLabel,
                        variant: sideLabel == 'SELL'
                            ? AppStatusVariant.danger
                            : AppStatusVariant.success,
                      ),
                      AppStatusBadge(
                        label: exec.status.label,
                        variant: _strategyStatusVariant(exec.status),
                      ),
                    ],
                  ),
                  const SizedBox(height: AppSpacing.s4),
                  Text(
                    exec.strategyName,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: theme.textTheme.labelSmall?.copyWith(
                      color: palette.textSecondary,
                    ),
                  ),
                ],
              ),
        subtitle: isDesktopTable
            ? null
            : Padding(
                padding: const EdgeInsets.only(top: AppSpacing.s4),
                child: Wrap(
                  spacing: AppSpacing.s12,
                  runSpacing: AppSpacing.s4,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Text(
                      'Filled $filledQuantity / $requestedQuantity',
                      style: theme.textTheme.labelSmall?.copyWith(
                        color: palette.textSecondary,
                      ),
                    ),
                    Text(
                      averagePrice == null
                          ? 'Avg —'
                          : 'Avg ${InrFormatter.format(averagePrice)}',
                      style: AppTypography.financialNumber(
                        fontSize: 12,
                        fontWeight: FontWeight.w600,
                        color: palette.textPrimary,
                      ),
                    ),
                    pnlValue(compact: false),
                  ],
                ),
              ),
        children: [executionDetails()],
      );
    }

    return AppCard(
      padding: const EdgeInsets.only(bottom: AppSpacing.s8),
      header: Padding(
        padding: const EdgeInsets.fromLTRB(
          AppSpacing.s12,
          AppSpacing.s12,
          AppSpacing.s12,
          0,
        ),
        child: AppSectionHeader(
          title: 'Recommendation Executions (${filtered.length})',
        ),
      ),
      child: filtered.isEmpty
          ? Padding(
              padding: const EdgeInsets.fromLTRB(
                AppSpacing.s12,
                0,
                AppSpacing.s12,
                AppSpacing.s4,
              ),
              child: Row(
                children: [
                  Icon(Icons.receipt_long_outlined, color: palette.textMuted),
                  const SizedBox(width: AppSpacing.s8),
                  Expanded(
                    child: Text(
                      'No executions match the selected filters.',
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: palette.textSecondary,
                      ),
                    ),
                  ),
                ],
              ),
            )
          : LayoutBuilder(
              builder: (context, constraints) {
                final isDesktopTable = constraints.maxWidth >= 760;
                return Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    if (isDesktopTable) headerRow(),
                    for (var index = 0; index < filtered.length; index++) ...[
                      buildExecutionRow(
                        filtered[index],
                        isDesktopTable: isDesktopTable,
                      ),
                      if (index < filtered.length - 1)
                        const AppDivider(height: AppSpacing.s4),
                    ],
                  ],
                );
              },
            ),
    );
  }

  Widget _buildOrdersSection(
    BuildContext context, {
    required AppColorPalette palette,
    required DateTime now,
    required bool isSimulated,
  }) {
    final theme = Theme.of(context);
    final query = _query.trim().toLowerCase();

    final filteredOrders = widget.orderRepository.orders
        .where((order) {
          if (!_orderMatchesTab(order)) return false;
          if (!_matchesDateFilter(order.submittedAt, now)) return false;
          if (query.isEmpty) return true;
          return order.tradingSymbol.toLowerCase().contains(query) ||
              order.instrumentName.toLowerCase().contains(query) ||
              order.orderReference.toLowerCase().contains(query);
        })
        .toList(growable: false);

    return AppCard(
      header: AppSectionHeader(
        title: 'Broker Orders (${filteredOrders.length})',
      ),
      child: filteredOrders.isEmpty
          ? AppEmptyState(
              icon: const Icon(Icons.swap_vert_circle_outlined),
              title: 'No Matching Orders',
              description: 'Broker orders submitted for your confirmed executions will appear here.',
            )
          : ListView.separated(
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              itemCount: filteredOrders.length,
              separatorBuilder: (_, _) => const AppDivider(),
              itemBuilder: (context, index) {
                final order = filteredOrders[index];
                final priceDisplay = order.averageExecutionPrice > 0
                    ? 'Avg ${InrFormatter.format(order.averageExecutionPrice)}'
                    : (order.orderPrice != null
                          ? 'Limit ${InrFormatter.format(order.orderPrice!)}'
                          : 'Market');

                return InkWell(
                  onTap: () => _showOrderDetailsDialog(context, order),
                  borderRadius: AppRadius.smallAll,
                  child: Padding(
                    padding: const EdgeInsets.symmetric(
                      vertical: AppSpacing.s12,
                    ),
                    child: LayoutBuilder(
                      builder: (context, constraints) {
                        final isCompact = constraints.maxWidth < 580;

                        final left = Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Wrap(
                              spacing: AppSpacing.s8,
                              runSpacing: AppSpacing.s4,
                              crossAxisAlignment: WrapCrossAlignment.center,
                              children: [
                                AppStatusBadge(
                                  label: order.side.code,
                                  variant: order.side == TradeSide.buy
                                      ? AppStatusVariant.success
                                      : AppStatusVariant.danger,
                                ),
                                Text(
                                  order.tradingSymbol,
                                  style: theme.textTheme.bodyMedium?.copyWith(
                                    color: palette.textPrimary,
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                                AppStatusBadge(
                                  label: order.status.label,
                                  variant: _orderStatusVariant(order.status),
                                ),
                              ],
                            ),
                            const SizedBox(height: 4),
                            Text(
                              '${order.orderReference} • ${order.exchangeCode} • ${order.productType.code} • ${_resolveBrokerLabel(accountId: order.brokerAccountId, fallbackLabel: order.brokerAccountLabel, fallbackBrokerName: order.brokerName)}',
                              style: theme.textTheme.bodySmall?.copyWith(
                                color: palette.textSecondary,
                              ),
                            ),
                            if (order.rejectionReason.isNotEmpty) ...[
                              const SizedBox(height: 2),
                              Text(
                                'Reason: ${order.rejectionReason}',
                                style: theme.textTheme.labelSmall?.copyWith(
                                  color: palette.textSecondary,
                                ),
                              ),
                            ],
                          ],
                        );

                        final right = Column(
                          crossAxisAlignment: isCompact
                              ? CrossAxisAlignment.start
                              : CrossAxisAlignment.end,
                          children: [
                            Text(
                              'Filled ${order.executedQuantity}/${order.quantity}',
                              style: AppTypography.financialNumber(
                                fontSize: 13.5,
                                fontWeight: FontWeight.w600,
                                color: palette.textPrimary,
                              ),
                            ),
                            const SizedBox(height: 2),
                            Text(
                              priceDisplay,
                              style: AppTypography.financialNumber(
                                fontSize: 12.5,
                                fontWeight: FontWeight.w500,
                                color: palette.textSecondary,
                              ),
                            ),
                            if (order.canCancel) ...[
                              const SizedBox(height: AppSpacing.s8),
                              AppButton(
                                text: 'Cancel',
                                variant: AppButtonVariant.outlined,
                                size: AppButtonSize.small,
                                enabled: !widget.orderRepository.isLoading,
                                onPressed: () => widget.orderRepository
                                    .cancelOrderAsync(order.id),
                              ),
                            ],
                          ],
                        );

                        if (isCompact) {
                          return Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              left,
                              const SizedBox(height: AppSpacing.s8),
                              right,
                            ],
                          );
                        }

                        return Row(
                          crossAxisAlignment: CrossAxisAlignment.center,
                          children: [
                            Expanded(child: left),
                            const SizedBox(width: AppSpacing.s16),
                            right,
                          ],
                        );
                      },
                    ),
                  ),
                );
              },
            ),
    );
  }

  Widget _buildTradesSection(
    BuildContext context, {
    required AppColorPalette palette,
    required DateTime now,
    required bool isSimulated,
  }) {
    final theme = Theme.of(context);
    final query = _query.trim().toLowerCase();
    final trades = widget.orderRepository.trades
        .where((trade) {
          if (!_matchesDateFilter(trade.executedAt, now)) return false;
          if (query.isEmpty) return true;
          return trade.tradingSymbol.toLowerCase().contains(query) ||
              trade.orderReference.toLowerCase().contains(query) ||
              trade.tradeId.toLowerCase().contains(query);
        })
        .toList(growable: false);

    return AppCard(
      header: AppSectionHeader(
        title: 'Trade History & Executed Fills (${trades.length})',
      ),
      child: trades.isEmpty
          ? const AppEmptyState(
              icon: Icon(Icons.history_rounded),
              title: 'No Executed Fills',
              description:
                  'Actual fills from executed broker orders will appear here.',
            )
          : ListView.separated(
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              itemCount: trades.length,
              separatorBuilder: (_, _) => const AppDivider(),
              itemBuilder: (context, index) {
                final trade = trades[index];
                return Padding(
                  padding: const EdgeInsets.symmetric(vertical: AppSpacing.s12),
                  child: LayoutBuilder(
                    builder: (context, constraints) {
                      final isCompact = constraints.maxWidth < 460;
                      final left = Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Wrap(
                            spacing: AppSpacing.s8,
                            runSpacing: AppSpacing.s4,
                            crossAxisAlignment: WrapCrossAlignment.center,
                            children: [
                              AppStatusBadge(
                                label: trade.side.code,
                                variant: trade.side == TradeSide.buy
                                    ? AppStatusVariant.success
                                    : AppStatusVariant.danger,
                              ),
                              Text(
                                trade.tradingSymbol,
                                style: theme.textTheme.bodyMedium?.copyWith(
                                  color: palette.textPrimary,
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                              Text(
                                trade.tradeId,
                                style: theme.textTheme.labelSmall?.copyWith(
                                  color: palette.textSecondary,
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 2),
                          Text(
                            'Order ${trade.orderReference} • ${trade.filledQuantity} qty @ ${InrFormatter.format(trade.fillPrice)} • ${_formatDateTime(trade.executedAt)}',
                            style: theme.textTheme.bodySmall?.copyWith(
                              color: palette.textSecondary,
                            ),
                          ),
                        ],
                      );
                      final right = Column(
                        crossAxisAlignment: isCompact
                            ? CrossAxisAlignment.start
                            : CrossAxisAlignment.end,
                        children: [
                          Text(
                            InrFormatter.format(trade.tradeValue),
                            style: AppTypography.financialNumber(
                              fontSize: 14,
                              fontWeight: FontWeight.w600,
                              color: palette.textPrimary,
                            ),
                          ),
                          if (trade.charges > 0) ...[
                            const SizedBox(height: 2),
                            Text(
                              'Charges: ${InrFormatter.format(trade.charges)}',
                              style: theme.textTheme.labelSmall?.copyWith(
                                color: palette.textMuted,
                              ),
                            ),
                          ],
                        ],
                      );

                      if (isCompact) {
                        return Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            left,
                            const SizedBox(height: AppSpacing.s8),
                            right,
                          ],
                        );
                      }

                      return Row(
                        children: [
                          Expanded(child: left),
                          const SizedBox(width: AppSpacing.s12),
                          right,
                        ],
                      );
                    },
                  ),
                );
              },
            ),
    );
  }
}

class _FilterChipPill extends StatelessWidget {
  const _FilterChipPill({
    required this.label,
    required this.selected,
    required this.semanticsLabel,
    required this.onTap,
  });

  final String label;
  final bool selected;
  final String semanticsLabel;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    return Semantics(
      button: true,
      selected: selected,
      label: semanticsLabel,
      child: Material(
        color: selected ? palette.interactiveContainer : palette.surfaceSubtle,
        shape: RoundedRectangleBorder(
          borderRadius: AppRadius.smallAll,
          side: BorderSide(
            color: selected ? palette.interactivePrimary : palette.border,
          ),
        ),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.symmetric(
              horizontal: AppSpacing.s12,
              vertical: AppSpacing.s8,
            ),
            child: Text(
              label,
              style: theme.textTheme.labelMedium?.copyWith(
                color: selected
                    ? palette.onInteractiveContainer
                    : palette.textSecondary,
                fontWeight: selected ? FontWeight.w700 : FontWeight.w500,
              ),
            ),
          ),
        ),
      ),
    );
  }
}
