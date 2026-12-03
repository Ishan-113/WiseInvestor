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
                              label: 'DEMO ORDER',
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
            if (isSimulated)
              const AppFeedbackBanner(
                title: 'My Trades — Executions & Fills (Demo)',
                message: 'Shows confirmed suggestion executions, broker order statuses, and executed fills. Accepted suggestions remain in Suggestions until confirmed.',
                variant: AppFeedbackVariant.info,
              )
            else
              AppCard(
                padding: const EdgeInsets.all(AppSpacing.s12),
                child: Row(
                  children: [
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            'My Trades & Executions',
                            style: theme.textTheme.titleSmall?.copyWith(
                              color: palette.textPrimary,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                          const SizedBox(height: 2),
                          Text(
                            'Confirmed suggestion executions, per-leg broker order statuses, and trade fills.',
                            style: theme.textTheme.bodySmall?.copyWith(
                              color: palette.textSecondary,
                            ),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(width: AppSpacing.s12),
                    AppButton(
                      text: 'Refresh',
                      variant: AppButtonVariant.outlined,
                      size: AppButtonSize.small,
                      icon: const Icon(Icons.refresh_rounded),
                      isLoading: widget.orderRepository.isLoading,
                      onPressed: widget.orderRepository.isLoading
                          ? null
                          : () => widget.orderRepository.refresh(),
                    ),
                  ],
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
                    hintText: 'Search by symbol, suggestion code, or execution code...',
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

    return AppCard(
      header: AppSectionHeader(
        title: 'Suggestion Executions (${filtered.length})',
        subtitle: 'Confirmed suggestion executions with broker account, per-leg status, and actual P&L',
      ),
      child: filtered.isEmpty
          ? const AppEmptyState(
              icon: Icon(Icons.receipt_long_outlined),
              title: 'No Matching Executions',
              description: 'Only confirmed trade executions appear in My Trades. Accepted suggestions wait in Suggestions until you confirm execution.',
            )
          : ListView.separated(
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              itemCount: filtered.length,
              separatorBuilder: (_, _) =>
                  const SizedBox(height: AppSpacing.s12),
              itemBuilder: (context, index) {
                final exec = filtered[index];
                final brokerDisplay = _resolveBrokerLabel(
                  accountId: exec.brokerAccountId,
                  fallbackLabel: exec.brokerAccountLabel,
                  fallbackBrokerName: exec.brokerName,
                );
                final pnl = exec.actualNetPnl;

                return Container(
                  padding: const EdgeInsets.all(AppSpacing.s12),
                  decoration: BoxDecoration(
                    color: palette.surfaceSubtle,
                    borderRadius: AppRadius.mediumAll,
                    border: Border.all(color: palette.border),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Expanded(
                            child: Wrap(
                              spacing: AppSpacing.s8,
                              runSpacing: AppSpacing.s4,
                              crossAxisAlignment: WrapCrossAlignment.center,
                              children: [
                                Text(
                                  exec.strategyName,
                                  style: theme.textTheme.titleSmall?.copyWith(
                                    color: palette.textPrimary,
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                                AppStatusBadge(
                                  label: exec.status.label,
                                  variant: _strategyStatusVariant(exec.status),
                                ),
                                if (exec.recommendationCode != null)
                                  AppStatusBadge(
                                    label: exec.recommendationVersion != null
                                        ? '${exec.recommendationCode} (v${exec.recommendationVersion})'
                                        : exec.recommendationCode!,
                                    variant: AppStatusVariant.info,
                                  ),
                              ],
                            ),
                          ),
                          Wrap(
                            spacing: AppSpacing.s8,
                            children: [
                              if (exec.recommendationId != null &&
                                  widget.onOpenSuggestion != null)
                                AppButton(
                                  text: 'Suggestion',
                                  variant: AppButtonVariant.text,
                                  size: AppButtonSize.small,
                                  onPressed: () => widget.onOpenSuggestion!(
                                    exec.recommendationId!,
                                  ),
                                ),
                              if (!isSimulated && !exec.isDemo)
                                AppButton(
                                  text: 'Reconcile Status',
                                  variant: AppButtonVariant.outlined,
                                  size: AppButtonSize.small,
                                  enabled: !widget.orderRepository.isLoading,
                                  onPressed: () => widget.orderRepository
                                      .reconcileExecution(exec.id),
                                ),
                            ],
                          ),
                        ],
                      ),
                      const SizedBox(height: AppSpacing.s4),
                      Text(
                        '${exec.executionCode} • $brokerDisplay • ${_formatDateTime(exec.initiatedAt)}'
                        '${exec.totalLots != null ? ' • Lots: ${exec.totalLots}' : ''}',
                        style: theme.textTheme.bodySmall?.copyWith(
                          color: palette.textSecondary,
                        ),
                      ),
                      const SizedBox(height: AppSpacing.s4),
                      Wrap(
                        spacing: AppSpacing.s16,
                        runSpacing: AppSpacing.s4,
                        children: [
                          if (exec.underlyingSymbol.isNotEmpty)
                            Text(
                              'Symbol: ${exec.underlyingSymbol}',
                              style: theme.textTheme.labelSmall?.copyWith(
                                color: palette.textSecondary,
                              ),
                            ),
                          if (exec.expiryDate.isNotEmpty)
                            Text(
                              'Expiry: ${exec.expiryDate}',
                              style: theme.textTheme.labelSmall?.copyWith(
                                color: palette.textSecondary,
                              ),
                            ),
                          Text(
                            'Actual P&L: ${pnl != null ? InrFormatter.format(pnl, signed: true) : 'Not available'}',
                            style: AppTypography.financialNumber(
                              fontSize: 12,
                              fontWeight: FontWeight.w600,
                              color: pnl == null
                                  ? palette.textSecondary
                                  : (pnl >= 0
                                        ? semantic.positive
                                        : semantic.negative),
                            ),
                          ),
                        ],
                      ),
                      if (exec.remarks != null && exec.remarks!.isNotEmpty) ...[
                        const SizedBox(height: AppSpacing.s8),
                        Text(
                          exec.remarks!,
                          style: theme.textTheme.bodySmall?.copyWith(
                            color: exec.status == StrategyExecutionStatus.failed
                                ? semantic.negative
                                : palette.textSecondary,
                          ),
                        ),
                      ],
                      if (exec.legs.isNotEmpty) ...[
                        const SizedBox(height: AppSpacing.s8),
                        const AppDivider(),
                        const SizedBox(height: AppSpacing.s8),
                        for (final leg in exec.legs)
                          Padding(
                            padding: const EdgeInsets.symmetric(
                              vertical: AppSpacing.s4,
                            ),
                            child: Row(
                              crossAxisAlignment: CrossAxisAlignment.center,
                              children: [
                                Expanded(
                                  child: Column(
                                    crossAxisAlignment:
                                        CrossAxisAlignment.start,
                                    children: [
                                      Wrap(
                                        spacing: AppSpacing.s8,
                                        runSpacing: AppSpacing.s4,
                                        crossAxisAlignment:
                                            WrapCrossAlignment.center,
                                        children: [
                                          AppStatusBadge(
                                            label: leg.side.code,
                                            variant: leg.side == TradeSide.buy
                                                ? AppStatusVariant.success
                                                : AppStatusVariant.danger,
                                          ),
                                          Text(
                                            'Leg #${leg.legNumber}: ${leg.tradingSymbol}',
                                            style: theme.textTheme.bodySmall
                                                ?.copyWith(
                                                  color: palette.textPrimary,
                                                  fontWeight: FontWeight.w600,
                                                ),
                                          ),
                                          AppStatusBadge(
                                            label: leg.status.label,
                                            variant: _legStatusVariant(
                                              leg.status,
                                            ),
                                          ),
                                        ],
                                      ),
                                      const SizedBox(height: 2),
                                      Text(
                                        'Filled ${leg.filledQuantity}/${leg.requestedQuantity}'
                                        '${leg.averageFillPrice > 0 ? ' @ ${InrFormatter.format(leg.averageFillPrice)}' : (leg.limitPrice != null ? ' • Limit ${InrFormatter.format(leg.limitPrice!)}' : '')}'
                                        '${leg.remarks != null && leg.remarks!.isNotEmpty ? ' • ${leg.remarks}' : ''}',
                                        style: theme.textTheme.labelSmall
                                            ?.copyWith(
                                              color: palette.textSecondary,
                                            ),
                                      ),
                                    ],
                                  ),
                                ),
                                if (leg.status.isCancellable &&
                                    leg.linkedOrderId.isNotEmpty) ...[
                                  const SizedBox(width: AppSpacing.s8),
                                  AppButton(
                                    text: 'Cancel Leg',
                                    variant: AppButtonVariant.outlined,
                                    size: AppButtonSize.small,
                                    enabled: !widget.orderRepository.isLoading,
                                    onPressed: () => widget.orderRepository
                                        .cancelOrderAsync(leg.linkedOrderId),
                                  ),
                                ],
                              ],
                            ),
                          ),
                      ],
                    ],
                  ),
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
        subtitle: 'Individual broker leg orders — tap to inspect or cancel eligible open orders',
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
        subtitle:
            'Actual partial and full fills recorded across your broker orders',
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
