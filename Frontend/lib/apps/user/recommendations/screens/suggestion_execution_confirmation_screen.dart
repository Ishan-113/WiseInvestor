import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../../shared/api_parsing.dart';
import '../../shared/broker_boundary.dart';
import '../../trading/data/order_repository.dart';
import '../../trading/models/trading_models.dart';
import '../models/recommendation_models.dart';

/// Dedicated Final Execution Confirmation screen where the user reviews the
/// complete read-only researcher strategy, selected broker account, risk
/// warnings, and explicitly taps `CONFIRM & EXECUTE` to submit orders.
class SuggestionExecutionConfirmationScreen extends StatefulWidget {
  const SuggestionExecutionConfirmationScreen({
    super.key,
    required this.recommendation,
    required this.selectedAccount,
    required this.orderRepository,
    this.onOpenTrades,
  });

  final WiseRecommendation recommendation;
  final ConnectedBrokerAccount selectedAccount;
  final OrderRepository orderRepository;
  final VoidCallback? onOpenTrades;

  @override
  State<SuggestionExecutionConfirmationScreen> createState() =>
      _SuggestionExecutionConfirmationScreenState();
}

class _SuggestionExecutionConfirmationScreenState
    extends State<SuggestionExecutionConfirmationScreen> {
  late final String _idempotencyKey;
  final _amoPrice = TextEditingController();
  bool _afterMarket = false;
  bool _intentLocked = false;

  bool get _canChooseAmo {
    final rec = widget.recommendation;
    return widget.selectedAccount.supportsAmo &&
        rec.category == RecommendationCategory.equity &&
        rec.legs.length == 1 &&
        rec.legs.single.productType == 'CNC';
  }

  bool get _validAmoPrice {
    final price = _amoPrice.text.trim();
    return RegExp(r'^\d{1,10}(\.\d{1,4})?$').hasMatch(price) &&
        (double.tryParse(price) ?? 0) > 0;
  }

  @override
  void dispose() {
    _amoPrice.dispose();
    super.dispose();
  }

  bool _isSubmitting = false;
  String? _submitError;
  SimulatedStrategyExecution? _result;

  @override
  void initState() {
    super.initState();
    _idempotencyKey =
        'rec-${widget.recommendation.id}-v${widget.recommendation.version}-${widget.selectedAccount.id}-${DateTime.now().microsecondsSinceEpoch}';
  }

  Future<void> _confirmAndExecute() async {
    if (_isSubmitting ||
        _result != null ||
        (_afterMarket && (!_canChooseAmo || !_validAmoPrice))) {
      return;
    }
    setState(() {
      _isSubmitting = true;
      _intentLocked = true;
      _submitError = null;
    });

    try {
      final execution = await widget.orderRepository.executeRecommendation(
        recommendationId: widget.recommendation.id,
        executionMode: 'ASSISTED',
        brokerAccountId: widget.selectedAccount.id,
        brokerAccountLabel: widget.selectedAccount.displayLabel,
        brokerName: widget.selectedAccount.brokerName,
        recommendationCode: widget.recommendation.recommendationCode,
        recommendationVersion: widget.recommendation.version,
        strategyName: widget.recommendation.title,
        underlyingSymbol: widget.recommendation.underlyingSymbol,
        expiryDate: widget.recommendation.expiryDate,
        lots: 1,
        idempotencyKey: _idempotencyKey,
        amoLegNumber: _afterMarket
            ? widget.recommendation.legs.single.legNumber
            : null,
        amoLimitPrice: _afterMarket ? _amoPrice.text.trim() : null,
      );
      if (!mounted) return;
      setState(() {
        _result = execution;
        _isSubmitting = false;
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _isSubmitting = false;
        _submitError = ApiParsing.friendlyError(
          error,
          fallback: 'Order submission did not complete. Verify status in My Trades before attempting again.',
        );
      });
    }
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

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;
    final rec = widget.recommendation;
    final acct = widget.selectedAccount;

    return Scaffold(
      appBar: AppBar(title: const Text('Final Execution Confirmation')),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(AppSpacing.s16),
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 880),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                if (_result == null)
                  const AppFeedbackBanner(
                    title: 'Final Review Before Broker Submission',
                    message: 'Review the exact researcher-defined legs and selected broker account below. Orders are submitted to your broker ONLY when you tap CONFIRM & EXECUTE.',
                    variant: AppFeedbackVariant.warning,
                  )
                else
                  _buildOutcomeBanner(_result!),
                const SizedBox(height: AppSpacing.s16),
                AppCard(
                  header: AppSectionHeader(
                    title: '${rec.recommendationCode} • v${rec.version}',
                    subtitle: rec.title,
                    trailing: AppStatusBadge(
                      label: rec.directionSummary,
                      variant:
                          rec.strategyType == RecommendationStrategyType.bearish
                          ? AppStatusVariant.danger
                          : AppStatusVariant.success,
                    ),
                  ),
                  child: Column(
                    children: [
                      AppInfoRow(
                        label: 'Instrument & Exchange',
                        value: '${rec.underlyingSymbol} (${rec.exchangeCode})',
                      ),
                      const AppDivider(),
                      AppInfoRow(
                        label: 'Strategy & Validity',
                        value:
                            '${rec.strategyType.label} • ${rec.category.label} • ${rec.validity.label}',
                      ),
                      if (rec.expiryDate != null) ...[
                        const AppDivider(),
                        AppInfoRow(label: 'Expiry', value: rec.expiryDate!),
                      ],
                      const AppDivider(),
                      AppInfoRow(
                        label: 'Selected Broker Account',
                        value:
                            '${acct.displayLabel} (Client: ${acct.brokerClientId})',
                      ),
                      const AppDivider(),
                      AppInfoRow(
                        label: rec.category == RecommendationCategory.equity
                            ? 'Quantity'
                            : 'Quantity / Lots',
                        value: rec.legs.isEmpty
                            ? (rec.category == RecommendationCategory.equity
                                  ? 'Researcher-defined'
                                  : 'Researcher-defined (1 lot)')
                            : rec.legs
                                  .map(
                                    (l) =>
                                        rec.category ==
                                            RecommendationCategory.equity
                                        ? 'Leg #${l.legNumber}: Qty ${l.recommendedQuantity}'
                                        : 'Leg #${l.legNumber}: ${l.recommendedQuantity} ${l.quantityType.toLowerCase()} (Lot ${l.lotSize})',
                                  )
                                  .join(', '),
                      ),
                      const AppDivider(),
                      AppInfoRow(
                        label: 'Estimated Capital / Margin',
                        value: rec.estimatedCapital != null
                            ? '${InrFormatter.format(rec.estimatedCapital!)}${rec.capitalSource != null ? ' (${rec.capitalSource})' : ''}'
                            : 'Not available',
                      ),
                      const AppDivider(),
                      AppInfoRow(
                        label: 'Risk Profile',
                        value: rec.riskLevel.label,
                      ),
                    ],
                  ),
                ),
                if (rec.legs.isNotEmpty) ...[
                  const SizedBox(height: AppSpacing.s16),
                  AppCard(
                    header: AppSectionHeader(
                      title: 'Strategy Legs (${rec.legs.length})',
                      subtitle:
                          'Read-only researcher-defined orders to be submitted',
                    ),
                    child: ListView.separated(
                      shrinkWrap: true,
                      physics: const NeverScrollableScrollPhysics(),
                      itemCount: rec.legs.length,
                      separatorBuilder: (_, _) => const AppDivider(),
                      itemBuilder: (context, index) {
                        final leg = rec.legs[index];
                        return Padding(
                          padding: const EdgeInsets.symmetric(
                            vertical: AppSpacing.s8,
                          ),
                          child: Row(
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
                                  crossAxisAlignment: CrossAxisAlignment.start,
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
                                      rec.category ==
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
                                  ],
                                ),
                              ),
                            ],
                          ),
                        );
                      },
                    ),
                  ),
                ],
                if (rec.riskNotes != null && rec.riskNotes!.isNotEmpty) ...[
                  const SizedBox(height: AppSpacing.s16),
                  AppFeedbackBanner(
                    title: 'Risk Warning',
                    message: rec.riskNotes!,
                    variant: AppFeedbackVariant.info,
                  ),
                ],
                if (_canChooseAmo && _result == null) ...[
                  const SizedBox(height: AppSpacing.s16),
                  SwitchListTile(
                    title: const Text('After Market Order (AMO)'),
                    subtitle: const Text(
                      'Queue with Zerodha for the next trading session. A fill is not guaranteed.',
                    ),
                    value: _afterMarket,
                    onChanged: _intentLocked
                        ? null
                        : (value) => setState(() => _afterMarket = value),
                  ),
                  if (_afterMarket)
                    TextField(
                      controller: _amoPrice,
                      enabled: !_intentLocked,
                      keyboardType: const TextInputType.numberWithOptions(
                        decimal: true,
                      ),
                      decoration: const InputDecoration(
                        labelText: 'Limit price (₹)',
                      ),
                      onChanged: (_) => setState(() {}),
                    ),
                ],
                if (_submitError != null) ...[
                  const SizedBox(height: AppSpacing.s16),
                  AppFeedbackBanner(
                    title: 'Execution Error',
                    message: _submitError!,
                    variant: AppFeedbackVariant.error,
                  ),
                ],
                if (_result != null) ...[
                  const SizedBox(height: AppSpacing.s16),
                  AppCard(
                    header: AppSectionHeader(
                      title: 'Execution Record: ${_result!.executionCode}',
                      trailing: AppStatusBadge(
                        label: _result!.status.label,
                        variant: _execStatusVariant(_result!.status),
                      ),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        if (_result!.remarks != null &&
                            _result!.remarks!.isNotEmpty) ...[
                          Text(
                            _result!.remarks!,
                            style: theme.textTheme.bodySmall?.copyWith(
                              color: palette.textSecondary,
                            ),
                          ),
                          const SizedBox(height: AppSpacing.s8),
                        ],
                        for (final leg in _result!.legs) ...[
                          Padding(
                            padding: const EdgeInsets.symmetric(
                              vertical: AppSpacing.s4,
                            ),
                            child: Row(
                              mainAxisAlignment: MainAxisAlignment.spaceBetween,
                              children: [
                                Expanded(
                                  child: Text(
                                    'Leg #${leg.legNumber}: ${leg.tradingSymbol} (${leg.filledQuantity}/${leg.requestedQuantity})',
                                    style: AppTypography.financialNumber(
                                      fontSize: 13,
                                      fontWeight: FontWeight.w500,
                                      color: palette.textPrimary,
                                    ),
                                  ),
                                ),
                                AppStatusBadge(
                                  label: leg.status.label,
                                  variant: _legStatusVariant(leg.status),
                                ),
                              ],
                            ),
                          ),
                        ],
                        if (widget.onOpenTrades != null) ...[
                          const SizedBox(height: AppSpacing.s12),
                          AppButton(
                            text: 'View in My Trades',
                            variant: AppButtonVariant.outlined,
                            onPressed: () {
                              Navigator.of(context).pop();
                              widget.onOpenTrades!();
                            },
                          ),
                        ],
                      ],
                    ),
                  ),
                ] else ...[
                  const SizedBox(height: AppSpacing.s24),
                  AppButton(
                    text: _isSubmitting
                        ? 'Submitting to Broker...'
                        : (_afterMarket
                              ? 'CONFIRM & QUEUE AMO'
                              : 'CONFIRM & EXECUTE'),
                    isFullWidth: true,
                    isLoading: _isSubmitting,
                    enabled:
                        !_isSubmitting &&
                        acct.isUsableForOrders &&
                        (!_afterMarket || _validAmoPrice),
                    icon: const Icon(Icons.verified_outlined),
                    onPressed: _confirmAndExecute,
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }

  Widget _buildOutcomeBanner(SimulatedStrategyExecution execution) {
    return switch (execution.status) {
      StrategyExecutionStatus.completed => const AppFeedbackBanner(
        title: 'Execution Completed',
        message: 'All legs in this recommendation execution have been filled by your connected broker.',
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
}
