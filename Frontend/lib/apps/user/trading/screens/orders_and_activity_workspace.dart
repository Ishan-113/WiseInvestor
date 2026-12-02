import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_semantic_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../data/order_repository.dart';
import '../models/trading_models.dart';

enum ActivityWorkspaceTab {
  all('All'),
  orders('Orders'),
  strategies('Strategy Orders'),
  trades('Trades'),
  activity('Account Activity');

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

/// Unified Order Management and Account Activity workspace backed by the shared
/// session [OrderRepository].
///
/// Clearly separates:
/// - **Orders**: Instructions and their execution lifecycle (Open, Pending,
///   Partially filled, Executed, Rejected, Cancelled).
/// - **Multi-Leg Strategy Orders**: Strategy execution batch status separated
///   from individual leg status.
/// - **Trades**: Actual partial or full executions / fills.
/// - **Account Activity**: Broader financial transactions (Trades, SIPs,
///   Dividends, and Charges).
class OrdersAndActivityWorkspace extends StatefulWidget {
  const OrdersAndActivityWorkspace({
    super.key,
    required this.orderRepository,
    this.initialTab = ActivityWorkspaceTab.all,
    this.clock,
  });

  final OrderRepository orderRepository;
  final ActivityWorkspaceTab initialTab;
  final DateTime Function()? clock;

  @override
  State<OrdersAndActivityWorkspace> createState() =>
      _OrdersAndActivityWorkspaceState();
}

class _OrdersAndActivityWorkspaceState
    extends State<OrdersAndActivityWorkspace> {
  final TextEditingController _orderSearchController = TextEditingController();

  late ActivityWorkspaceTab _activeTab;
  String _orderQuery = '';
  OrderStatus? _statusFilter;
  OrderDateFilter _dateFilter = OrderDateFilter.all;
  AccountActivityCategory? _activityCategoryFilter;

  @override
  void initState() {
    super.initState();
    _activeTab = widget.initialTab;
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
    _orderSearchController.dispose();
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
            final dialogWidth = (MediaQuery.sizeOf(context).width - 80).clamp(
              240.0,
              460.0,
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
                          const AppStatusBadge(
                            label: 'DEMONSTRATION ORDER',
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
                      if (current.brokerAccountLabel != null) ...[
                        const AppDivider(),
                        AppInfoRow(
                          label: 'Broker Account (Demo)',
                          value: current.brokerAccountLabel!,
                        ),
                      ],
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
                        label: 'Quantity (Executed / Total)',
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
                          label: 'Avg. Fill Price (Demo)',
                          value: InrFormatter.format(
                            current.averageExecutionPrice,
                          ),
                        ),
                      ],
                      const AppDivider(),
                      AppInfoRow(
                        label: 'Est. Charges (Demo)',
                        value: InrFormatter.format(
                          current.estimatedCharges.totalCharges,
                        ),
                      ),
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
                          title: 'Rejection Reason (Simulated)',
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
                    text: 'Cancel Demo Order',
                    variant: AppButtonVariant.outlined,
                    onPressed: () {
                      widget.orderRepository.cancelOrder(current.id);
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

    return ListenableBuilder(
      listenable: widget.orderRepository,
      builder: (context, _) {
        final showOrders =
            _activeTab == ActivityWorkspaceTab.all ||
            _activeTab == ActivityWorkspaceTab.orders;
        final showStrategies =
            _activeTab == ActivityWorkspaceTab.all ||
            _activeTab == ActivityWorkspaceTab.strategies;
        final showTrades =
            _activeTab == ActivityWorkspaceTab.all ||
            _activeTab == ActivityWorkspaceTab.trades;
        final showActivity =
            _activeTab == ActivityWorkspaceTab.all ||
            _activeTab == ActivityWorkspaceTab.activity;

        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const AppFeedbackBanner(
              title: 'Simulated Orders, Fills & Account Activity (Demo)',
              message: 'Orders represent instructions and lifecycle state; Trades represent actual fills; Account Activity covers SIPs, dividends, charges, and settlements.',
              variant: AppFeedbackVariant.info,
            ),
            const SizedBox(height: AppSpacing.s16),
            Wrap(
              spacing: AppSpacing.s8,
              runSpacing: AppSpacing.s8,
              children: [
                for (final tab in ActivityWorkspaceTab.values)
                  _FilterChipPill(
                    label: tab.label,
                    selected: _activeTab == tab,
                    semanticsLabel: 'Switch to ${tab.label} view',
                    onTap: () => setState(() => _activeTab = tab),
                  ),
              ],
            ),
            if (showOrders) ...[
              const SizedBox(height: AppSpacing.s16),
              _buildOrdersSection(context, palette: palette, now: now),
            ],
            if (showStrategies) ...[
              const SizedBox(height: AppSpacing.s24),
              _buildStrategiesSection(context, palette: palette),
            ],
            if (showTrades) ...[
              const SizedBox(height: AppSpacing.s24),
              _buildTradesSection(context, palette: palette),
            ],
            if (showActivity) ...[
              const SizedBox(height: AppSpacing.s24),
              _buildAccountActivitySection(context, palette: palette),
            ],
          ],
        );
      },
    );
  }

  Widget _buildOrdersSection(
    BuildContext context, {
    required AppColorPalette palette,
    required DateTime now,
  }) {
    final theme = Theme.of(context);
    final query = _orderQuery.trim().toLowerCase();

    final filteredOrders = widget.orderRepository.orders
        .where((order) {
          if (_statusFilter != null && order.status != _statusFilter) {
            return false;
          }
          if (!_matchesDateFilter(order.submittedAt, now)) {
            return false;
          }
          if (query.isEmpty) return true;
          return order.tradingSymbol.toLowerCase().contains(query) ||
              order.instrumentName.toLowerCase().contains(query) ||
              order.orderReference.toLowerCase().contains(query);
        })
        .toList(growable: false);

    return AppCard(
      header: AppSectionHeader(
        title: 'Orders (${filteredOrders.length})',
        subtitle: 'Order instructions & lifecycle status — tap an order to inspect or cancel eligible open/pending orders',
        trailing: const AppStatusBadge(
          label: 'Demo Order Book',
          variant: AppStatusVariant.neutral,
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          AppSearchTextField(
            controller: _orderSearchController,
            hintText: 'Search orders by symbol or reference...',
            semanticsLabel: 'Search orders',
            onChanged: (v) => setState(() => _orderQuery = v),
            onCleared: () => setState(() => _orderQuery = ''),
          ),
          const SizedBox(height: AppSpacing.s12),
          Wrap(
            spacing: AppSpacing.s8,
            runSpacing: AppSpacing.s8,
            children: [
              _FilterChipPill(
                label: 'All Statuses',
                selected: _statusFilter == null,
                semanticsLabel: 'Filter orders by All Statuses',
                onTap: () => setState(() => _statusFilter = null),
              ),
              for (final status in OrderStatus.values)
                _FilterChipPill(
                  label: status.label,
                  selected: _statusFilter == status,
                  semanticsLabel: 'Filter orders by ${status.label}',
                  onTap: () => setState(() => _statusFilter = status),
                ),
            ],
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
                  semanticsLabel: 'Filter orders by ${df.label}',
                  onTap: () => setState(() => _dateFilter = df),
                ),
            ],
          ),
          const SizedBox(height: AppSpacing.s16),
          if (filteredOrders.isEmpty)
            AppEmptyState(
              icon: const Icon(Icons.receipt_long_outlined),
              title: 'No Matching Orders',
              description: 'No demonstration orders match the active status, date, or search filters.',
              action: AppButton(
                text: 'Reset order filters',
                variant: AppButtonVariant.outlined,
                size: AppButtonSize.small,
                onPressed: () {
                  _orderSearchController.clear();
                  setState(() {
                    _orderQuery = '';
                    _statusFilter = null;
                    _dateFilter = OrderDateFilter.all;
                  });
                },
              ),
            )
          else
            ListView.separated(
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
                          : (order.triggerPrice != null
                                ? 'Trigger ${InrFormatter.format(order.triggerPrice!)}'
                                : 'Market'));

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
                                if (order.isStrategyLeg)
                                  AppStatusBadge(
                                    label: 'Leg #${order.legNumber}',
                                    variant: AppStatusVariant.neutral,
                                  ),
                              ],
                            ),
                            const SizedBox(height: 4),
                            Text(
                              '${order.orderReference} • ${order.exchangeCode} • ${order.orderType.label} • ${order.productType.code}'
                              '${order.brokerAccountLabel != null ? ' • ${order.brokerAccountLabel}' : ''}',
                              style: theme.textTheme.bodySmall?.copyWith(
                                color: palette.textSecondary,
                              ),
                            ),
                            const SizedBox(height: 2),
                            Text(
                              _formatDateTime(order.submittedAt),
                              style: theme.textTheme.labelSmall?.copyWith(
                                color: palette.textMuted,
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
                              'Exec ${order.executedQuantity}/${order.quantity}',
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
                                onPressed: () => widget.orderRepository
                                    .cancelOrder(order.id),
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
        ],
      ),
    );
  }

  Widget _buildStrategiesSection(
    BuildContext context, {
    required AppColorPalette palette,
  }) {
    final theme = Theme.of(context);
    final executions = widget.orderRepository.strategyExecutions;

    return AppCard(
      header: AppSectionHeader(
        title: 'Multi-Leg Strategy Executions (${executions.length})',
        subtitle: 'Overall strategy batch status tracked independently from individual leg statuses (Demo)',
      ),
      child: executions.isEmpty
          ? const AppEmptyState(
              title: 'No Strategy Executions',
              description: 'Submit a multi-leg strategy from the Trade tab to inspect leg-level execution status.',
            )
          : ListView.separated(
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              itemCount: executions.length,
              separatorBuilder: (_, _) =>
                  const SizedBox(height: AppSpacing.s16),
              itemBuilder: (context, index) {
                final exec = executions[index];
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
                      Wrap(
                        spacing: AppSpacing.s8,
                        runSpacing: AppSpacing.s8,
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
                            label: 'Strategy: ${exec.status.label}',
                            variant: _strategyStatusVariant(exec.status),
                          ),
                          Text(
                            exec.executionCode,
                            style: theme.textTheme.labelSmall?.copyWith(
                              color: palette.textSecondary,
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 4),
                      Text(
                        '${exec.underlyingSymbol} • Expiry ${exec.expiryDate} • ${exec.isNetDebit ? 'Est. Net Debit' : 'Est. Net Credit'}: ${InrFormatter.format(exec.netPremiumAmount)}'
                        '${exec.brokerAccountLabel != null ? ' • ${exec.brokerAccountLabel}' : ''}',
                        style: theme.textTheme.bodySmall?.copyWith(
                          color: palette.textSecondary,
                        ),
                      ),
                      const SizedBox(height: AppSpacing.s12),
                      const AppDivider(),
                      const SizedBox(height: AppSpacing.s8),
                      for (final leg in exec.legs) ...[
                        Padding(
                          padding: const EdgeInsets.symmetric(
                            vertical: AppSpacing.s4,
                          ),
                          child: Row(
                            crossAxisAlignment: CrossAxisAlignment.center,
                            children: [
                              Expanded(
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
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
                                          label: 'Leg: ${leg.status.label}',
                                          variant: _legStatusVariant(
                                            leg.status,
                                          ),
                                        ),
                                      ],
                                    ),
                                    const SizedBox(height: 2),
                                    Text(
                                      'Filled ${leg.filledQuantity}/${leg.requestedQuantity}'
                                      '${leg.averageFillPrice > 0 ? ' @ ${InrFormatter.format(leg.averageFillPrice)}' : (leg.limitPrice != null ? ' • Limit ${InrFormatter.format(leg.limitPrice!)}' : '')}',
                                      style: theme.textTheme.labelSmall
                                          ?.copyWith(
                                            color: palette.textSecondary,
                                          ),
                                    ),
                                  ],
                                ),
                              ),
                              if (leg.status.isCancellable) ...[
                                const SizedBox(width: AppSpacing.s8),
                                AppButton(
                                  text: 'Cancel Leg',
                                  variant: AppButtonVariant.outlined,
                                  size: AppButtonSize.small,
                                  onPressed: () => widget.orderRepository
                                      .cancelOrder(leg.linkedOrderId),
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

  Widget _buildTradesSection(
    BuildContext context, {
    required AppColorPalette palette,
  }) {
    final theme = Theme.of(context);
    final trades = widget.orderRepository.trades;

    return AppCard(
      header: AppSectionHeader(
        title: 'Executed Trades (${trades.length})',
        subtitle: 'Actual partial and full fills generated by simulated orders (distinct from order instructions)',
        trailing: const AppStatusBadge(
          label: 'Demo Fills',
          variant: AppStatusVariant.neutral,
        ),
      ),
      child: trades.isEmpty
          ? const AppEmptyState(
              title: 'No Executed Trades',
              description: 'Filled simulated orders will appear here.',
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
                          const SizedBox(height: 2),
                          Text(
                            'Est. fees: ${InrFormatter.format(trade.charges)}',
                            style: theme.textTheme.labelSmall?.copyWith(
                              color: palette.textMuted,
                            ),
                          ),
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

  Widget _buildAccountActivitySection(
    BuildContext context, {
    required AppColorPalette palette,
  }) {
    final theme = Theme.of(context);
    final activities = widget.orderRepository.activities
        .where(
          (a) =>
              _activityCategoryFilter == null ||
              a.category == _activityCategoryFilter,
        )
        .toList(growable: false);

    return AppCard(
      header: AppSectionHeader(
        title: 'Account Activity & Ledger (${activities.length})',
        subtitle: 'Broader financial activity: trades, SIP installments, dividends, and statutory charges (Demo)',
        trailing: const AppStatusBadge(
          label: 'Demo Ledger',
          variant: AppStatusVariant.neutral,
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Wrap(
            spacing: AppSpacing.s8,
            runSpacing: AppSpacing.s8,
            children: [
              _FilterChipPill(
                label: 'All Activity',
                selected: _activityCategoryFilter == null,
                semanticsLabel: 'Filter account activity by All',
                onTap: () => setState(() => _activityCategoryFilter = null),
              ),
              for (final cat in AccountActivityCategory.values)
                _FilterChipPill(
                  label: cat.label,
                  selected: _activityCategoryFilter == cat,
                  semanticsLabel: 'Filter account activity by ${cat.label}',
                  onTap: () => setState(() => _activityCategoryFilter = cat),
                ),
            ],
          ),
          const SizedBox(height: AppSpacing.s16),
          if (activities.isEmpty)
            AppEmptyState(
              icon: const Icon(Icons.account_balance_wallet_outlined),
              title: 'No Account Activity',
              description:
                  'No transactions match the selected activity category.',
              action: _activityCategoryFilter != null
                  ? AppButton(
                      text: 'Show All Activity',
                      variant: AppButtonVariant.outlined,
                      size: AppButtonSize.small,
                      onPressed: () =>
                          setState(() => _activityCategoryFilter = null),
                    )
                  : null,
            )
          else
            ListView.separated(
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              itemCount: activities.length,
              separatorBuilder: (_, _) => const AppDivider(),
              itemBuilder: (context, index) {
                final item = activities[index];
                final semantics =
                    Theme.of(context).brightness == Brightness.dark
                    ? AppSemanticColors.dark
                    : AppSemanticColors.light;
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
                                label: item.category.label,
                                variant: switch (item.category) {
                                  AccountActivityCategory.dividend =>
                                    AppStatusVariant.success,
                                  AccountActivityCategory.charges =>
                                    AppStatusVariant.warning,
                                  _ => AppStatusVariant.info,
                                },
                              ),
                              Text(
                                item.title,
                                style: theme.textTheme.bodyMedium?.copyWith(
                                  color: palette.textPrimary,
                                  fontWeight: FontWeight.w600,
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 2),
                          Text(
                            '${item.symbol} • ${item.quantityLabel} • ${InrFormatter.formatDate(item.timestamp)}',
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
                            InrFormatter.format(
                              item.isCredit ? item.amount : -item.amount,
                              signed: true,
                            ),
                            style: AppTypography.financialNumber(
                              fontSize: 14,
                              fontWeight: FontWeight.w600,
                              color: item.isCredit
                                  ? semantics.positive
                                  : palette.textPrimary,
                            ),
                          ),
                          const SizedBox(height: 2),
                          Text(
                            item.statusLabel,
                            style: theme.textTheme.labelSmall?.copyWith(
                              color: palette.textSecondary,
                            ),
                          ),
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
        ],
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
