import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../../account/screens/broker_connections_screen.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../../markets/data/market_repository.dart';
import '../../markets/models/market_models.dart';
import '../../shared/broker_boundary.dart';
import '../data/order_repository.dart';
import '../models/trading_models.dart';
import '../utils/charges_calculator.dart';
import 'broker_account_selector.dart';

/// Equity Buy/Sell order ticket with broker account selection, validation,
/// estimated statutory charges, review step, and simulated submission.
class EquityTradeTicket extends StatefulWidget {
  const EquityTradeTicket({
    super.key,
    required this.marketRepository,
    required this.orderRepository,
    required this.brokerGateway,
    this.brokerRepository,
    this.initialInstrument,
    this.initialSide = TradeSide.buy,
    this.onViewOrders,
  });

  final MarketRepository marketRepository;
  final OrderRepository orderRepository;
  final BrokerGateway brokerGateway;
  final BrokerConnectionRepository? brokerRepository;
  final MarketInstrument? initialInstrument;
  final TradeSide initialSide;
  final VoidCallback? onViewOrders;

  @override
  State<EquityTradeTicket> createState() => _EquityTradeTicketState();
}

class _EquityTradeTicketState extends State<EquityTradeTicket> {
  final TextEditingController _qtyController = TextEditingController(text: '1');
  final TextEditingController _limitPriceController = TextEditingController();
  final TextEditingController _triggerPriceController = TextEditingController();

  late List<MarketInstrument> _tradableInstruments;
  late MarketInstrument _selectedInstrument;
  late TradeSide _side;
  late String _exchangeCode;
  OrderType _orderType = OrderType.market;
  ProductType _productType = ProductType.cnc;
  OrderSimulationOutcome _simulationOutcome = OrderSimulationOutcome.executed;

  String? _quantityError;
  String? _limitError;
  String? _triggerError;
  String? _accountError;
  String? _selectedAccountId;
  bool _hasExplicitSelection = false;
  bool _showClearedNotice = false;
  SimulatedOrderRecord? _lastSubmittedOrder;

  @override
  void initState() {
    super.initState();
    _tradableInstruments = widget.marketRepository
        .getAllInstruments()
        .where((i) => i.category != InstrumentCategory.marketIndex)
        .toList(growable: false);
    _selectedInstrument =
        widget.initialInstrument != null &&
            widget.initialInstrument!.category != InstrumentCategory.marketIndex
        ? widget.initialInstrument!
        : _tradableInstruments.first;
    _side = widget.initialSide;
    _exchangeCode = _selectedInstrument.exchangeCode;
    _syncDefaultPrices();
    widget.brokerRepository?.addListener(_onBrokerRepoChanged);
    _syncBrokerSelection(notifyState: false);
  }

  @override
  void didUpdateWidget(covariant EquityTradeTicket oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.brokerRepository != oldWidget.brokerRepository) {
      oldWidget.brokerRepository?.removeListener(_onBrokerRepoChanged);
      widget.brokerRepository?.addListener(_onBrokerRepoChanged);
      _syncBrokerSelection(notifyState: false);
    }
    if (widget.initialInstrument != null &&
        widget.initialInstrument != oldWidget.initialInstrument &&
        widget.initialInstrument!.category != InstrumentCategory.marketIndex) {
      setState(() {
        _selectedInstrument = widget.initialInstrument!;
        _exchangeCode = _selectedInstrument.exchangeCode;
        _side = widget.initialSide;
        _syncDefaultPrices();
        _clearErrors();
        _lastSubmittedOrder = null;
      });
    } else if (widget.initialSide != oldWidget.initialSide) {
      setState(() {
        _side = widget.initialSide;
        _lastSubmittedOrder = null;
      });
    }
  }

  @override
  void dispose() {
    widget.brokerRepository?.removeListener(_onBrokerRepoChanged);
    _qtyController.dispose();
    _limitPriceController.dispose();
    _triggerPriceController.dispose();
    super.dispose();
  }

  void _onBrokerRepoChanged() {
    if (!mounted) return;
    _syncBrokerSelection(notifyState: true);
  }

  BrokerSelectionState _computeSelectionState() {
    final repo = widget.brokerRepository;
    if (repo == null) {
      final fallback = widget.brokerGateway.getActiveAccount();
      final legacyAccount = ConnectedBrokerAccount(
        id: fallback.accountId,
        brokerCode: fallback.brokerCode,
        brokerName: fallback.brokerName,
        brokerClientId: fallback.accountId,
        accountAlias: fallback.accountAlias,
        status: BrokerAccountStatus.connected,
        lastAuthenticatedAt: DateTime(2026, 11, 30, 9, 0),
        lastSyncAt: DateTime(2026, 11, 30, 9, 0),
        availableDemoMargin: fallback.availableDemoMargin,
        isSimulated: fallback.isSimulated,
      );
      return BrokerSelectionState(
        usableAccounts: <ConnectedBrokerAccount>[legacyAccount],
        allAccounts: <ConnectedBrokerAccount>[legacyAccount],
        selectedAccountId: legacyAccount.id,
        selectedAccount: legacyAccount,
        hasExplicitSelection: true,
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

  void _syncDefaultPrices() {
    _limitPriceController.text = _selectedInstrument.lastPrice.toStringAsFixed(
      2,
    );
    _triggerPriceController.text = _selectedInstrument.lastPrice
        .toStringAsFixed(2);
    if (_selectedInstrument.isDerivative && _productType == ProductType.cnc) {
      _productType = ProductType.nrml;
    } else if (!_selectedInstrument.isDerivative &&
        _productType == ProductType.nrml) {
      _productType = ProductType.cnc;
    }
  }

  void _clearErrors() {
    _quantityError = null;
    _limitError = null;
    _triggerError = null;
  }

  int? get _parsedQuantity => int.tryParse(_qtyController.text.trim());
  double? get _parsedLimit =>
      double.tryParse(_limitPriceController.text.trim());
  double? get _parsedTrigger =>
      double.tryParse(_triggerPriceController.text.trim());

  bool _isMultipleOfTick(double value, double tickSize) {
    if (tickSize <= 0) return true;
    final scaled = value / tickSize;
    return (scaled - scaled.round()).abs() < 1e-4;
  }

  bool _validateInputs() {
    String? qtyErr;
    String? limErr;
    String? trigErr;

    final qty = _parsedQuantity;
    if (qty == null || qty <= 0) {
      qtyErr = 'Enter a valid positive quantity.';
    } else if (_selectedInstrument.lotSize > 1 &&
        qty % _selectedInstrument.lotSize != 0) {
      qtyErr =
          'Quantity must be a multiple of lot size (${_selectedInstrument.lotSize}).';
    }

    if (_orderType.requiresLimitPrice) {
      final lim = _parsedLimit;
      if (lim == null || lim <= 0) {
        limErr = 'Enter a positive limit price.';
      } else if (!_isMultipleOfTick(lim, _selectedInstrument.tickSize)) {
        limErr =
            'Price must be a multiple of ₹${_selectedInstrument.tickSize.toStringAsFixed(2)} tick size.';
      }
    }

    if (_orderType.requiresTriggerPrice) {
      final trig = _parsedTrigger;
      if (trig == null || trig <= 0) {
        trigErr = 'Enter a positive trigger price.';
      } else if (!_isMultipleOfTick(trig, _selectedInstrument.tickSize)) {
        trigErr =
            'Trigger must be a multiple of ₹${_selectedInstrument.tickSize.toStringAsFixed(2)} tick size.';
      }
    }

    setState(() {
      _quantityError = qtyErr;
      _limitError = limErr;
      _triggerError = trigErr;
    });

    return qtyErr == null && limErr == null && trigErr == null;
  }

  Future<void> _openInstrumentPicker() async {
    var query = '';
    final chosen = await showDialog<MarketInstrument>(
      context: context,
      builder: (dialogContext) {
        return StatefulBuilder(
          builder: (context, setDialogState) {
            final matches = _tradableInstruments
                .where((inst) {
                  if (query.trim().isEmpty) return true;
                  final q = query.trim().toLowerCase();
                  return inst.tradingSymbol.toLowerCase().contains(q) ||
                      inst.name.toLowerCase().contains(q);
                })
                .toList(growable: false);

            final dialogWidth = (MediaQuery.sizeOf(context).width - 80).clamp(
              240.0,
              420.0,
            );
            return AlertDialog(
              title: const Text('Select Instrument'),
              content: SizedBox(
                width: dialogWidth,
                height: 300,
                child: Column(
                  children: [
                    AppSearchTextField(
                      hintText: 'Search symbol or name...',
                      onChanged: (v) => setDialogState(() => query = v),
                      onCleared: () => setDialogState(() => query = ''),
                    ),
                    const SizedBox(height: AppSpacing.s12),
                    Expanded(
                      child: matches.isEmpty
                          ? const Center(
                              child: AppEmptyState(
                                icon: Icon(Icons.search_off_rounded),
                                title: 'No Matching Instruments',
                                description:
                                    'Try another symbol or company name.',
                              ),
                            )
                          : ListView.separated(
                              itemCount: matches.length,
                              separatorBuilder: (_, _) => const AppDivider(),
                              itemBuilder: (context, index) {
                                final inst = matches[index];
                                return ListTile(
                                  dense: true,
                                  contentPadding: EdgeInsets.zero,
                                  title: Text(
                                    '${inst.tradingSymbol} (${inst.exchangeCode})',
                                  ),
                                  subtitle: Text(
                                    inst.name,
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                  ),
                                  trailing: Text(
                                    InrFormatter.format(inst.lastPrice),
                                    style: AppTypography.financialNumber(
                                      fontSize: 13,
                                    ),
                                  ),
                                  onTap: () =>
                                      Navigator.of(dialogContext).pop(inst),
                                );
                              },
                            ),
                    ),
                  ],
                ),
              ),
              actions: [
                AppButton(
                  text: 'Cancel',
                  variant: AppButtonVariant.text,
                  onPressed: () => Navigator.of(dialogContext).pop(),
                ),
              ],
            );
          },
        );
      },
    );

    if (chosen != null && mounted) {
      setState(() {
        _selectedInstrument = chosen;
        _exchangeCode = chosen.exchangeCode;
        _qtyController.text = '${chosen.lotSize}';
        _syncDefaultPrices();
        _clearErrors();
      });
    }
  }

  Future<void> _openBrokerConnections({
    required bool openReviewOnReturn,
  }) async {
    final repo = widget.brokerRepository;
    if (repo == null) return;
    final wasEmpty = _computeSelectionState().hasNoUsableAccounts;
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
    final updatedState = _computeSelectionState();
    if (openReviewOnReturn &&
        wasEmpty &&
        updatedState.selectedAccount != null &&
        _validateInputs()) {
      await _reviewOrder();
    }
  }

  Future<void> _reviewOrder() async {
    final selectionState = _computeSelectionState();
    final inputsValid = _validateInputs();

    if (selectionState.hasNoUsableAccounts) {
      setState(() {
        _accountError =
            'Connect an active broker account before submitting an order.';
      });
      return;
    }

    if (selectionState.selectedAccount == null) {
      setState(() {
        _accountError = 'Select a broker account before reviewing this order.';
      });
      return;
    }

    if (!inputsValid) return;

    final selectedAccount = selectionState.selectedAccount!;

    final draft = EquityOrderDraft(
      instrument: _selectedInstrument,
      side: _side,
      exchangeCode: _exchangeCode,
      orderType: _orderType,
      productType: _productType,
      quantity: _parsedQuantity!,
      limitPrice: _orderType.requiresLimitPrice ? _parsedLimit : null,
      triggerPrice: _orderType.requiresTriggerPrice ? _parsedTrigger : null,
      brokerAccountId: selectedAccount.id,
      brokerName: selectedAccount.brokerName,
      brokerAccountLabel: selectedAccount.displayLabel,
    );

    final charges = ChargesCalculator.estimateEquity(
      orderValue: draft.estimatedOrderValue,
      side: draft.side,
      productType: draft.productType,
    );

    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) {
        final dialogWidth = (MediaQuery.sizeOf(dialogContext).width - 80).clamp(
          240.0,
          440.0,
        );
        return AlertDialog(
          title: const Text('Review Demonstration Order'),
          content: SizedBox(
            width: dialogWidth,
            child: SingleChildScrollView(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const AppFeedbackBanner(
                    title: 'SIMULATION ONLY — NOT SENT TO BROKER',
                    message: 'Confirming records a local demonstration order in Order Management. No live broker order is placed.',
                    variant: AppFeedbackVariant.warning,
                  ),
                  const SizedBox(height: AppSpacing.s12),
                  AppInfoRow(
                    label: 'Broker Account (Demo)',
                    value: selectedAccount.displayLabel,
                  ),
                  const AppDivider(),
                  AppInfoRow(
                    label: 'Instrument',
                    value:
                        '${draft.instrument.tradingSymbol} (${draft.exchangeCode})',
                  ),
                  const AppDivider(),
                  AppInfoRow(
                    label: 'Action & Product',
                    value: '${draft.side.label} • ${draft.productType.code}',
                  ),
                  const AppDivider(),
                  AppInfoRow(label: 'Order Type', value: draft.orderType.label),
                  const AppDivider(),
                  AppInfoRow(label: 'Quantity', value: '${draft.quantity}'),
                  if (draft.limitPrice != null) ...[
                    const AppDivider(),
                    AppInfoRow(
                      label: 'Limit Price',
                      value: InrFormatter.format(draft.limitPrice!),
                    ),
                  ],
                  if (draft.triggerPrice != null) ...[
                    const AppDivider(),
                    AppInfoRow(
                      label: 'Trigger Price',
                      value: InrFormatter.format(draft.triggerPrice!),
                    ),
                  ],
                  const AppDivider(),
                  AppInfoRow(
                    label: 'Est. Order Value',
                    value: InrFormatter.format(draft.estimatedOrderValue),
                  ),
                  const AppDivider(),
                  AppInfoRow(
                    label: 'Est. Charges (Demo)',
                    value: InrFormatter.format(charges.totalCharges),
                  ),
                  const AppDivider(),
                  AppInfoRow(
                    label: 'Demo Simulation Outcome',
                    value: _simulationOutcome.label,
                  ),
                ],
              ),
            ),
          ),
          actions: [
            AppButton(
              text: 'Edit Order',
              variant: AppButtonVariant.outlined,
              onPressed: () => Navigator.of(dialogContext).pop(false),
            ),
            AppButton(
              text: 'Submit Demo Order',
              onPressed: () => Navigator.of(dialogContext).pop(true),
            ),
          ],
        );
      },
    );

    if (confirmed == true && mounted) {
      final submitted = widget.orderRepository.submitEquityOrder(
        draft,
        simulation: _simulationOutcome,
      );
      setState(() {
        _lastSubmittedOrder = submitted;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final selectionState = _computeSelectionState();
    final selectedBroker = selectionState.selectedAccount;
    final subtitleAccount = selectedBroker != null
        ? selectedBroker.displayLabel
        : 'Broker connection required to submit';
    final availableDemoMargin = selectedBroker?.availableDemoMargin ?? 0.0;
    final qty = (_parsedQuantity ?? 0).clamp(0, 1000000);
    final refPrice = _orderType.requiresLimitPrice
        ? (_parsedLimit ?? _selectedInstrument.lastPrice)
        : (_orderType == OrderType.slm
              ? (_parsedTrigger ?? _selectedInstrument.lastPrice)
              : _selectedInstrument.lastPrice);
    final orderValue = qty * refPrice;
    final charges = ChargesCalculator.estimateEquity(
      orderValue: orderValue,
      side: _side,
      productType: _productType,
    );

    final availableProducts = _selectedInstrument.isDerivative
        ? <ProductType>[ProductType.nrml, ProductType.mis]
        : <ProductType>[ProductType.cnc, ProductType.mis];

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (_lastSubmittedOrder != null) ...[
          AppCard(
            borderColor: palette.interactivePrimary,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Wrap(
                  spacing: AppSpacing.s8,
                  runSpacing: AppSpacing.s8,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    const AppStatusBadge(
                      label: 'DEMONSTRATION ORDER',
                      variant: AppStatusVariant.warning,
                    ),
                    AppStatusBadge(
                      label: _lastSubmittedOrder!.status.label,
                      variant: switch (_lastSubmittedOrder!.status) {
                        OrderStatus.executed => AppStatusVariant.success,
                        OrderStatus.rejected => AppStatusVariant.danger,
                        OrderStatus.cancelled => AppStatusVariant.neutral,
                        _ => AppStatusVariant.info,
                      },
                    ),
                    Text(
                      _lastSubmittedOrder!.orderReference,
                      style: theme.textTheme.labelMedium?.copyWith(
                        color: palette.textSecondary,
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: AppSpacing.s8),
                Text(
                  '${_lastSubmittedOrder!.side.label} ${_lastSubmittedOrder!.quantity} ${_lastSubmittedOrder!.tradingSymbol} (${_lastSubmittedOrder!.orderType.label}) recorded locally in demo mode.',
                  style: theme.textTheme.titleSmall?.copyWith(
                    color: palette.textPrimary,
                    fontWeight: FontWeight.w600,
                  ),
                ),
                const SizedBox(height: AppSpacing.s4),
                Text(
                  'This is a DEMONSTRATION order and was NOT sent to a broker or executed on an exchange.',
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: palette.textSecondary,
                  ),
                ),
                if (_lastSubmittedOrder!.brokerAccountLabel != null) ...[
                  const SizedBox(height: AppSpacing.s4),
                  Text(
                    'Selected Account (Demo): ${_lastSubmittedOrder!.brokerAccountLabel}',
                    style: theme.textTheme.labelMedium?.copyWith(
                      color: palette.textPrimary,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ],
                if (widget.onViewOrders != null) ...[
                  const SizedBox(height: AppSpacing.s12),
                  AppButton(
                    text: 'View in Order Management & Activity',
                    variant: AppButtonVariant.outlined,
                    size: AppButtonSize.small,
                    onPressed: widget.onViewOrders,
                  ),
                ],
              ],
            ),
          ),
          const SizedBox(height: AppSpacing.s16),
        ],
        LayoutBuilder(
          builder: (context, constraints) {
            final isWide = constraints.maxWidth >= 880;
            final orderFormCard = AppCard(
              header: AppSectionHeader(
                title: 'Equity Order Ticket',
                subtitle: '$subtitleAccount • Simulated pre-trade checks',
                trailing: const AppStatusBadge(
                  label: 'Demo Mode',
                  variant: AppStatusVariant.warning,
                ),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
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
                      },
                      onConnectOrManageBroker: () =>
                          _openBrokerConnections(openReviewOnReturn: true),
                    ),
                    const SizedBox(height: AppSpacing.s16),
                  ],
                  Material(
                    color: palette.surfaceSubtle,
                    shape: RoundedRectangleBorder(
                      borderRadius: AppRadius.mediumAll,
                      side: BorderSide(color: palette.border),
                    ),
                    clipBehavior: Clip.antiAlias,
                    child: InkWell(
                      onTap: _openInstrumentPicker,
                      child: Padding(
                        padding: const EdgeInsets.all(AppSpacing.s12),
                        child: Row(
                          children: [
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    'Selected Instrument',
                                    style: theme.textTheme.labelSmall?.copyWith(
                                      color: palette.textSecondary,
                                    ),
                                  ),
                                  const SizedBox(height: 2),
                                  Text(
                                    '${_selectedInstrument.tradingSymbol} — ${_selectedInstrument.name}',
                                    style: theme.textTheme.titleSmall?.copyWith(
                                      color: palette.textPrimary,
                                      fontWeight: FontWeight.w600,
                                    ),
                                  ),
                                  const SizedBox(height: 2),
                                  Text(
                                    'Simulated LTP: ${InrFormatter.format(_selectedInstrument.lastPrice)} • Tick ₹${_selectedInstrument.tickSize.toStringAsFixed(2)}',
                                    style: theme.textTheme.bodySmall?.copyWith(
                                      color: palette.textSecondary,
                                    ),
                                  ),
                                ],
                              ),
                            ),
                            const SizedBox(width: AppSpacing.s8),
                            AppButton(
                              text: 'Change',
                              variant: AppButtonVariant.outlined,
                              size: AppButtonSize.small,
                              onPressed: _openInstrumentPicker,
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
                  const SizedBox(height: AppSpacing.s16),
                  Wrap(
                    spacing: AppSpacing.s8,
                    runSpacing: AppSpacing.s8,
                    children: [
                      for (final side in TradeSide.values)
                        _SelectablePill(
                          label: side.label,
                          selected: _side == side,
                          semanticsLabel: 'Select ${side.label} direction',
                          onTap: () => setState(() => _side = side),
                        ),
                      const SizedBox(width: AppSpacing.s8),
                      for (final ex in _selectedInstrument.supportedExchanges)
                        _SelectablePill(
                          label: ex,
                          selected: _exchangeCode == ex,
                          semanticsLabel: 'Select $ex exchange',
                          onTap: () => setState(() => _exchangeCode = ex),
                        ),
                    ],
                  ),
                  const SizedBox(height: AppSpacing.s16),
                  AppDropdown<ProductType>(
                    label: 'Product Type',
                    value: availableProducts.contains(_productType)
                        ? _productType
                        : availableProducts.first,
                    items: [
                      for (final p in availableProducts)
                        DropdownMenuItem<ProductType>(
                          value: p,
                          child: Text(p.label),
                        ),
                    ],
                    onChanged: (val) {
                      if (val != null) setState(() => _productType = val);
                    },
                  ),
                  const SizedBox(height: AppSpacing.s16),
                  Text(
                    'Order Type',
                    style: theme.textTheme.labelMedium?.copyWith(
                      color: palette.textPrimary,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  const SizedBox(height: AppSpacing.s8),
                  Wrap(
                    spacing: AppSpacing.s8,
                    runSpacing: AppSpacing.s8,
                    children: [
                      for (final type in OrderType.values)
                        _SelectablePill(
                          label: type.label,
                          selected: _orderType == type,
                          semanticsLabel: 'Select ${type.label} order type',
                          onTap: () {
                            setState(() {
                              _orderType = type;
                              _clearErrors();
                            });
                          },
                        ),
                    ],
                  ),
                  const SizedBox(height: AppSpacing.s16),
                  AppTextField(
                    controller: _qtyController,
                    label: 'Quantity',
                    isRequired: true,
                    keyboardType: TextInputType.number,
                    errorText: _quantityError,
                    helperText: _selectedInstrument.lotSize > 1
                        ? 'Lot size: ${_selectedInstrument.lotSize}'
                        : 'Shares / units',
                    onChanged: (_) => setState(() => _quantityError = null),
                  ),
                  const SizedBox(height: AppSpacing.s8),
                  Wrap(
                    spacing: AppSpacing.s8,
                    children: [
                      for (final delta in const <int>[1, 5, 10, 25])
                        ActionChip(
                          label: Text('+$delta'),
                          onPressed: () {
                            final current = _parsedQuantity ?? 0;
                            final step = delta * _selectedInstrument.lotSize;
                            setState(() {
                              _qtyController.text = '${current + step}';
                              _quantityError = null;
                            });
                          },
                        ),
                    ],
                  ),
                  if (_orderType.requiresLimitPrice) ...[
                    const SizedBox(height: AppSpacing.s16),
                    AppTextField(
                      controller: _limitPriceController,
                      label: 'Limit Price (INR)',
                      isRequired: true,
                      prefixText: '₹ ',
                      keyboardType: const TextInputType.numberWithOptions(
                        decimal: true,
                      ),
                      errorText: _limitError,
                      onChanged: (_) => setState(() => _limitError = null),
                    ),
                  ],
                  if (_orderType.requiresTriggerPrice) ...[
                    const SizedBox(height: AppSpacing.s16),
                    AppTextField(
                      controller: _triggerPriceController,
                      label: 'Trigger Price (INR)',
                      isRequired: true,
                      prefixText: '₹ ',
                      keyboardType: const TextInputType.numberWithOptions(
                        decimal: true,
                      ),
                      errorText: _triggerError,
                      onChanged: (_) => setState(() => _triggerError = null),
                    ),
                  ],
                  const SizedBox(height: AppSpacing.s16),
                  AppDropdown<OrderSimulationOutcome>(
                    label: 'Demo Submission Outcome',
                    helperText: 'Controls how this demonstration order behaves in Order Management',
                    value: _simulationOutcome,
                    items: [
                      for (final outcome in OrderSimulationOutcome.values)
                        DropdownMenuItem<OrderSimulationOutcome>(
                          value: outcome,
                          child: Text(outcome.label),
                        ),
                    ],
                    onChanged: (val) {
                      if (val != null) setState(() => _simulationOutcome = val);
                    },
                  ),
                  const SizedBox(height: AppSpacing.s24),
                  AppButton(
                    text: selectionState.hasNoUsableAccounts
                        ? 'Connect Broker to Submit'
                        : 'Review ${_side.label} Order',
                    isFullWidth: true,
                    enabled: !selectionState.hasNoUsableAccounts,
                    onPressed: selectionState.hasNoUsableAccounts
                        ? null
                        : _reviewOrder,
                  ),
                ],
              ),
            );

            final summaryCard = AppCard(
              header: const AppSectionHeader(
                title: 'Order Value & Estimated Charges',
                subtitle:
                    'Estimates only — final charges depend on broker execution',
                trailing: AppStatusBadge(
                  label: 'Estimate',
                  variant: AppStatusVariant.neutral,
                ),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  AppInfoRow(
                    label: 'Reference Price',
                    value: InrFormatter.format(refPrice),
                  ),
                  const AppDivider(),
                  AppInfoRow(
                    label: 'Estimated Order Value',
                    value: InrFormatter.format(orderValue),
                  ),
                  const AppDivider(),
                  AppInfoRow(
                    label: 'Est. Brokerage',
                    value: InrFormatter.format(charges.brokerage),
                  ),
                  const AppDivider(),
                  AppInfoRow(
                    label: 'Est. Exchange & SEBI Fees',
                    value: InrFormatter.format(
                      charges.exchangeCharges + charges.sebiCharges,
                    ),
                  ),
                  const AppDivider(),
                  AppInfoRow(
                    label: 'Est. STT & Stamp Duty',
                    value: InrFormatter.format(charges.stt + charges.stampDuty),
                  ),
                  const AppDivider(),
                  AppInfoRow(
                    label: 'Est. GST (18%)',
                    value: InrFormatter.format(charges.gst),
                  ),
                  const AppDivider(),
                  AppInfoRow(
                    label: 'Total Estimated Charges',
                    value: InrFormatter.format(charges.totalCharges),
                  ),
                  const SizedBox(height: AppSpacing.s12),
                  Container(
                    padding: const EdgeInsets.all(AppSpacing.s12),
                    decoration: BoxDecoration(
                      color: palette.surfaceSubtle,
                      borderRadius: AppRadius.mediumAll,
                      border: Border.all(color: palette.border),
                    ),
                    child: Text(
                      selectedBroker != null
                          ? 'Demonstration Margin Available (${selectedBroker.shortAccountLabel}): ${InrFormatter.format(availableDemoMargin)}. Orders submitted here are simulated locally.'
                          : 'No connected broker account. Connect an account to submit demonstration orders.',
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: palette.textSecondary,
                      ),
                    ),
                  ),
                ],
              ),
            );

            if (isWide) {
              return Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(flex: 6, child: orderFormCard),
                  const SizedBox(width: AppSpacing.s16),
                  Expanded(flex: 4, child: summaryCard),
                ],
              );
            }

            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                orderFormCard,
                const SizedBox(height: AppSpacing.s16),
                summaryCard,
              ],
            );
          },
        ),
      ],
    );
  }
}

class _SelectablePill extends StatelessWidget {
  const _SelectablePill({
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
