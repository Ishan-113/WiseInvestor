import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../account/screens/broker_connections_screen.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../../recommendations/data/recommendation_repository.dart';
import '../../recommendations/models/recommendation_models.dart';
import '../../recommendations/widgets/related_recommendations_card.dart';
import '../../shared/broker_boundary.dart';
import '../data/order_repository.dart';
import '../models/trading_models.dart';
import '../utils/strategy_payoff_calculator.dart';
import 'broker_account_selector.dart';

enum _StrategyPreset {
  bullCallSpread('Bull Call Spread'),
  bearPutSpread('Bear Put Spread'),
  ironCondor('Iron Condor'),
  longStraddle('Long Straddle');

  const _StrategyPreset(this.label);

  final String label;
}

/// Multi-leg strategy builder with broker account selection, lot-size
/// awareness, validation, honest bounded/unbounded payoff calculations, and
/// simulated submission.
class StrategyBuilderView extends StatefulWidget {
  const StrategyBuilderView({
    super.key,
    required this.orderRepository,
    required this.recommendationRepository,
    required this.onSelectRecommendation,
    this.brokerRepository,
    this.brokerGateway = const SimulatedBrokerGateway(),
    this.initialRecommendation,
    this.onViewOrders,
  });

  final OrderRepository orderRepository;
  final RecommendationRepository recommendationRepository;
  final ValueChanged<WiseRecommendation> onSelectRecommendation;
  final BrokerConnectionRepository? brokerRepository;
  final BrokerGateway brokerGateway;
  final WiseRecommendation? initialRecommendation;
  final VoidCallback? onViewOrders;

  @override
  State<StrategyBuilderView> createState() => _StrategyBuilderViewState();
}

class _StrategyBuilderViewState extends State<StrategyBuilderView> {
  static const List<String> _underlyings = <String>['NIFTY', 'BANKNIFTY'];
  static const List<String> _expiries = <String>['2026-12-31', '2027-01-29'];

  final TextEditingController _nameController = TextEditingController();
  final TextEditingController _descController = TextEditingController();

  String _underlying = 'NIFTY';
  String _expiryDate = '2026-12-31';
  int? _linkedRecommendationId;
  List<StrategyLegDraft> _legs = <StrategyLegDraft>[];
  OrderSimulationOutcome _simulationOutcome = OrderSimulationOutcome.executed;
  bool _showValidationErrors = false;
  String? _accountError;
  String? _selectedAccountId;
  bool _hasExplicitSelection = false;
  bool _showClearedNotice = false;
  SimulatedStrategyExecution? _lastSubmittedStrategy;

  @override
  void initState() {
    super.initState();
    if (widget.initialRecommendation != null) {
      _loadFromRecommendation(widget.initialRecommendation!);
    } else {
      _applyPreset(_StrategyPreset.bullCallSpread);
    }
    widget.brokerRepository?.addListener(_onBrokerRepoChanged);
    _syncBrokerSelection(notifyState: false);
  }

  @override
  void didUpdateWidget(covariant StrategyBuilderView oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.brokerRepository != oldWidget.brokerRepository) {
      oldWidget.brokerRepository?.removeListener(_onBrokerRepoChanged);
      widget.brokerRepository?.addListener(_onBrokerRepoChanged);
      _syncBrokerSelection(notifyState: false);
    }
    if (widget.initialRecommendation != null &&
        widget.initialRecommendation != oldWidget.initialRecommendation) {
      setState(() {
        _loadFromRecommendation(widget.initialRecommendation!);
      });
    }
  }

  @override
  void dispose() {
    widget.brokerRepository?.removeListener(_onBrokerRepoChanged);
    _nameController.dispose();
    _descController.dispose();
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

  int _lotSizeFor(String underlying) => underlying == 'BANKNIFTY' ? 30 : 75;

  List<double> _strikesFor(String underlying) {
    if (underlying == 'BANKNIFTY') {
      return const <double>[51000, 51500, 52000, 52500, 53000];
    }
    return const <double>[23800, 24000, 24200, 24500, 24800];
  }

  double _simulatedOptionPremium(
    String underlying,
    OptionType type,
    double strike,
  ) {
    final spot = underlying == 'BANKNIFTY' ? 51910.0 : 24185.0;
    final intrinsic = type == OptionType.ce
        ? (spot - strike).clamp(0.0, double.infinity)
        : (strike - spot).clamp(0.0, double.infinity);
    final distance = (spot - strike).abs();
    final timeValue = underlying == 'BANKNIFTY'
        ? (340.0 - distance * 0.14).clamp(55.0, 380.0)
        : (185.0 - distance * 0.16).clamp(32.0, 210.0);
    return double.parse((intrinsic + timeValue).toStringAsFixed(2));
  }

  String _optionSymbol(
    String underlying,
    String expiry,
    double strike,
    OptionType type,
  ) {
    final expiryTag = expiry == '2027-01-29' ? '27JAN' : '26DEC';
    return '$underlying$expiryTag${strike.toInt()}${type.code}';
  }

  void _loadFromRecommendation(WiseRecommendation rec) {
    _nameController.text = '${rec.title} (Demo Draft)';
    _descController.text = rec.description;
    _underlying = _underlyings.contains(rec.underlyingSymbol)
        ? rec.underlyingSymbol
        : 'NIFTY';
    _expiryDate = rec.expiryDate ?? '2026-12-31';
    _linkedRecommendationId = rec.id;

    final mappedLegs = <StrategyLegDraft>[];
    for (var i = 0; i < rec.legs.length; i++) {
      final l = rec.legs[i];
      final optType = l.optionType == 'PE'
          ? OptionType.pe
          : (l.optionType == 'CE' ? OptionType.ce : null);
      final strike = l.strikePrice;
      final ltp = optType != null && strike != null
          ? _simulatedOptionPremium(_underlying, optType, strike)
          : (l.entryPriceMax ?? 250.0);
      mappedLegs.add(
        StrategyLegDraft(
          legNumber: i + 1,
          underlyingSymbol: _underlying,
          tradingSymbol: l.tradingSymbol,
          instrumentName: l.instrumentName,
          exchangeCode: l.exchangeCode,
          side: l.transactionType == 'SELL' ? TradeSide.sell : TradeSide.buy,
          isOption: optType != null,
          optionType: optType,
          strikePrice: strike,
          expiryDate: l.expiryDate ?? _expiryDate,
          lotSize: l.lotSize,
          lots: l.quantityType == 'LOTS' ? l.recommendedQuantity : 1,
          orderType: OrderType.limit,
          productType: ProductType.nrml,
          simulatedLtp: ltp,
          limitPrice: ltp,
        ),
      );
    }
    _legs = mappedLegs;
    _showValidationErrors = false;
  }

  void _applyPreset(_StrategyPreset preset) {
    _underlying = 'NIFTY';
    _expiryDate = '2026-12-31';
    _linkedRecommendationId = null;
    final lotSize = _lotSizeFor(_underlying);

    StrategyLegDraft makeLeg({
      required int number,
      required TradeSide side,
      required OptionType optionType,
      required double strike,
    }) {
      final ltp = _simulatedOptionPremium(_underlying, optionType, strike);
      return StrategyLegDraft(
        legNumber: number,
        underlyingSymbol: _underlying,
        tradingSymbol: _optionSymbol(
          _underlying,
          _expiryDate,
          strike,
          optionType,
        ),
        instrumentName: '$_underlying ${strike.toInt()} ${optionType.code}',
        exchangeCode: 'NFO',
        side: side,
        isOption: true,
        optionType: optionType,
        strikePrice: strike,
        expiryDate: _expiryDate,
        lotSize: lotSize,
        lots: 1,
        orderType: OrderType.limit,
        productType: ProductType.nrml,
        simulatedLtp: ltp,
        limitPrice: ltp,
      );
    }

    switch (preset) {
      case _StrategyPreset.bullCallSpread:
        _nameController.text = 'NIFTY Bull Call Spread';
        _descController.text = 'Defined-risk bullish vertical spread: Buy 24200 CE + Sell 24500 CE.';
        _legs = <StrategyLegDraft>[
          makeLeg(
            number: 1,
            side: TradeSide.buy,
            optionType: OptionType.ce,
            strike: 24200,
          ),
          makeLeg(
            number: 2,
            side: TradeSide.sell,
            optionType: OptionType.ce,
            strike: 24500,
          ),
        ];
      case _StrategyPreset.bearPutSpread:
        _nameController.text = 'NIFTY Bear Put Spread';
        _descController.text = 'Defined-risk bearish vertical spread: Buy 24200 PE + Sell 23800 PE.';
        _legs = <StrategyLegDraft>[
          makeLeg(
            number: 1,
            side: TradeSide.buy,
            optionType: OptionType.pe,
            strike: 24200,
          ),
          makeLeg(
            number: 2,
            side: TradeSide.sell,
            optionType: OptionType.pe,
            strike: 23800,
          ),
        ];
      case _StrategyPreset.ironCondor:
        _nameController.text = 'NIFTY Iron Condor';
        _descController.text =
            'Range-bound 4-leg credit spread with protective outer wings.';
        _legs = <StrategyLegDraft>[
          makeLeg(
            number: 1,
            side: TradeSide.buy,
            optionType: OptionType.pe,
            strike: 23800,
          ),
          makeLeg(
            number: 2,
            side: TradeSide.sell,
            optionType: OptionType.pe,
            strike: 24000,
          ),
          makeLeg(
            number: 3,
            side: TradeSide.sell,
            optionType: OptionType.ce,
            strike: 24500,
          ),
          makeLeg(
            number: 4,
            side: TradeSide.buy,
            optionType: OptionType.ce,
            strike: 24800,
          ),
        ];
      case _StrategyPreset.longStraddle:
        _nameController.text = 'NIFTY Long Straddle';
        _descController.text =
            'Volatility expansion strategy: Buy ATM 24200 CE + Buy 24200 PE.';
        _legs = <StrategyLegDraft>[
          makeLeg(
            number: 1,
            side: TradeSide.buy,
            optionType: OptionType.ce,
            strike: 24200,
          ),
          makeLeg(
            number: 2,
            side: TradeSide.buy,
            optionType: OptionType.pe,
            strike: 24200,
          ),
        ];
    }
    _showValidationErrors = false;
  }

  void _addLeg() {
    if (_legs.length >= 6) return;
    final strikes = _strikesFor(_underlying);
    final strike = strikes[(_legs.length) % strikes.length];
    final optionType = _legs.length.isEven ? OptionType.ce : OptionType.pe;
    final ltp = _simulatedOptionPremium(_underlying, optionType, strike);

    setState(() {
      _legs = <StrategyLegDraft>[
        ..._legs,
        StrategyLegDraft(
          legNumber: _legs.length + 1,
          underlyingSymbol: _underlying,
          tradingSymbol: _optionSymbol(
            _underlying,
            _expiryDate,
            strike,
            optionType,
          ),
          instrumentName: '$_underlying ${strike.toInt()} ${optionType.code}',
          exchangeCode: 'NFO',
          side: TradeSide.buy,
          isOption: true,
          optionType: optionType,
          strikePrice: strike,
          expiryDate: _expiryDate,
          lotSize: _lotSizeFor(_underlying),
          lots: 1,
          orderType: OrderType.limit,
          productType: ProductType.nrml,
          simulatedLtp: ltp,
          limitPrice: ltp,
        ),
      ];
    });
  }

  void _removeLeg(int index) {
    final next = <StrategyLegDraft>[];
    for (var i = 0; i < _legs.length; i++) {
      if (i == index) continue;
      next.add(_legs[i].copyWith(legNumber: next.length + 1));
    }
    setState(() => _legs = next);
  }

  void _updateLeg(int index, StrategyLegDraft updated) {
    final next = List<StrategyLegDraft>.from(_legs);
    next[index] = updated;
    setState(() => _legs = next);
  }

  void _switchUnderlying(String nextUnderlying) {
    final strikes = _strikesFor(nextUnderlying);
    final lotSize = _lotSizeFor(nextUnderlying);
    setState(() {
      _underlying = nextUnderlying;
      _legs = _legs.asMap().entries.map((entry) {
        final idx = entry.key;
        final leg = entry.value;
        final optType = leg.optionType ?? OptionType.ce;
        final strike = strikes[idx % strikes.length];
        final ltp = _simulatedOptionPremium(nextUnderlying, optType, strike);
        return leg.copyWith(
          underlyingSymbol: nextUnderlying,
          tradingSymbol: _optionSymbol(
            nextUnderlying,
            _expiryDate,
            strike,
            optType,
          ),
          instrumentName: '$nextUnderlying ${strike.toInt()} ${optType.code}',
          lotSize: lotSize,
          strikePrice: strike,
          simulatedLtp: ltp,
          limitPrice: ltp,
        );
      }).toList();
    });
  }

  void _switchExpiry(String nextExpiry) {
    setState(() {
      _expiryDate = nextExpiry;
      _legs = _legs.map((leg) {
        final optType = leg.optionType ?? OptionType.ce;
        final strike = leg.strikePrice ?? _strikesFor(_underlying).first;
        return leg.copyWith(
          expiryDate: nextExpiry,
          tradingSymbol: _optionSymbol(
            _underlying,
            nextExpiry,
            strike,
            optType,
          ),
        );
      }).toList();
    });
  }

  MultiLegStrategyDraft _currentDraft({ConnectedBrokerAccount? account}) {
    return MultiLegStrategyDraft(
      strategyName: _nameController.text,
      description: _descController.text,
      underlyingSymbol: _underlying,
      expiryDate: _expiryDate,
      legs: _legs,
      recommendationId: _linkedRecommendationId,
      brokerAccountId: account?.id,
      brokerName: account?.brokerName,
      brokerAccountLabel: account?.displayLabel,
    );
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
        updatedState.selectedAccount != null) {
      await _reviewStrategy();
    }
  }

  Future<void> _reviewStrategy() async {
    final selectionState = _computeSelectionState();
    final draft = _currentDraft(account: selectionState.selectedAccount);
    final validation = StrategyPayoffCalculator.validate(draft);

    setState(() {
      _showValidationErrors = true;
      if (selectionState.hasNoUsableAccounts) {
        _accountError =
            'Connect an active broker account before submitting a strategy.';
      } else if (selectionState.selectedAccount == null) {
        _accountError =
            'Select a broker account before reviewing this strategy.';
      } else {
        _accountError = null;
      }
    });

    if (selectionState.hasNoUsableAccounts ||
        selectionState.selectedAccount == null ||
        !validation.isValid) {
      return;
    }

    final selectedAccount = selectionState.selectedAccount!;
    final analysis = StrategyPayoffCalculator.analyze(draft);

    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) {
        final dialogWidth = (MediaQuery.sizeOf(dialogContext).width - 80).clamp(
          240.0,
          500.0,
        );
        return AlertDialog(
          title: Text('Review Strategy: ${draft.strategyName.trim()}'),
          content: SizedBox(
            width: dialogWidth,
            child: SingleChildScrollView(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const AppFeedbackBanner(
                    title: 'SIMULATED STRATEGY SUBMISSION ONLY',
                    message: 'Submitting records a multi-leg demonstration execution locally. No orders are sent to a broker.',
                    variant: AppFeedbackVariant.warning,
                  ),
                  const SizedBox(height: AppSpacing.s12),
                  AppInfoRow(
                    label: 'Broker Account (Demo)',
                    value: selectedAccount.displayLabel,
                  ),
                  const AppDivider(),
                  for (final leg in draft.legs) ...[
                    AppInfoRow(
                      label:
                          'Leg #${leg.legNumber}: ${leg.side.code} ${leg.tradingSymbol}',
                      value:
                          '${leg.lots} lot(s) (${leg.totalQuantity} qty) @ ${InrFormatter.format(leg.effectivePrice)}',
                    ),
                    const AppDivider(),
                  ],
                  AppInfoRow(
                    label: analysis.isNetDebit
                        ? 'Estimated Net Debit'
                        : 'Estimated Net Credit',
                    value: InrFormatter.format(analysis.netPremiumAmount),
                  ),
                  const AppDivider(),
                  AppInfoRow(
                    label: 'Max Profit (at expiry)',
                    value: analysis.maxProfit != null
                        ? InrFormatter.format(analysis.maxProfit!)
                        : 'Unbounded / Not capped',
                  ),
                  const AppDivider(),
                  AppInfoRow(
                    label: 'Max Loss (at expiry)',
                    value: analysis.maxLoss != null
                        ? InrFormatter.format(analysis.maxLoss!)
                        : 'Unbounded / Not capped',
                  ),
                  const AppDivider(),
                  AppInfoRow(
                    label: 'Est. Statutory Charges',
                    value: InrFormatter.format(
                      analysis.estimatedCharges.totalCharges,
                    ),
                  ),
                ],
              ),
            ),
          ),
          actions: [
            AppButton(
              text: 'Back to Edit',
              variant: AppButtonVariant.outlined,
              onPressed: () => Navigator.of(dialogContext).pop(false),
            ),
            AppButton(
              text: 'Submit Simulated Strategy',
              onPressed: () => Navigator.of(dialogContext).pop(true),
            ),
          ],
        );
      },
    );

    if (confirmed == true && mounted) {
      final execution = widget.orderRepository.submitStrategyOrder(
        draft,
        simulation: _simulationOutcome,
      );
      setState(() => _lastSubmittedStrategy = execution);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final selectionState = _computeSelectionState();
    final draft = _currentDraft(account: selectionState.selectedAccount);
    final validation = StrategyPayoffCalculator.validate(draft);
    final analysis = StrategyPayoffCalculator.analyze(draft);
    final strategyRecommendations = widget.recommendationRepository
        .forStrategies();

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (_lastSubmittedStrategy != null) ...[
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
                      label: 'DEMONSTRATION STRATEGY',
                      variant: AppStatusVariant.warning,
                    ),
                    AppStatusBadge(
                      label:
                          'Strategy: ${_lastSubmittedStrategy!.status.label}',
                      variant: switch (_lastSubmittedStrategy!.status) {
                        StrategyExecutionStatus.completed =>
                          AppStatusVariant.success,
                        StrategyExecutionStatus.failed =>
                          AppStatusVariant.danger,
                        StrategyExecutionStatus.cancelled =>
                          AppStatusVariant.neutral,
                        _ => AppStatusVariant.info,
                      },
                    ),
                    Text(
                      _lastSubmittedStrategy!.executionCode,
                      style: theme.textTheme.labelMedium?.copyWith(
                        color: palette.textSecondary,
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: AppSpacing.s8),
                Text(
                  '${_lastSubmittedStrategy!.strategyName} submitted in demonstration mode (${_lastSubmittedStrategy!.legs.length} legs).',
                  style: theme.textTheme.titleSmall?.copyWith(
                    color: palette.textPrimary,
                    fontWeight: FontWeight.w600,
                  ),
                ),
                if (_lastSubmittedStrategy!.brokerAccountLabel != null) ...[
                  const SizedBox(height: AppSpacing.s4),
                  Text(
                    'Selected Account (Demo): ${_lastSubmittedStrategy!.brokerAccountLabel}',
                    style: theme.textTheme.labelMedium?.copyWith(
                      color: palette.textPrimary,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ],
                const SizedBox(height: AppSpacing.s8),
                Wrap(
                  spacing: AppSpacing.s8,
                  runSpacing: AppSpacing.s8,
                  children: [
                    for (final leg in _lastSubmittedStrategy!.legs)
                      AppStatusBadge(
                        label:
                            'Leg #${leg.legNumber} (${leg.side.code}): ${leg.status.label}',
                        variant: switch (leg.status) {
                          StrategyLegStatus.filled => AppStatusVariant.success,
                          StrategyLegStatus.rejected => AppStatusVariant.danger,
                          StrategyLegStatus.cancelled =>
                            AppStatusVariant.neutral,
                          _ => AppStatusVariant.info,
                        },
                      ),
                  ],
                ),
                if (widget.onViewOrders != null) ...[
                  const SizedBox(height: AppSpacing.s12),
                  AppButton(
                    text: 'Inspect in Strategy Orders',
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
        AppCard(
          header: const AppSectionHeader(
            title: 'Multi-Leg Strategy Builder',
            subtitle: 'Configure coherent option strategies with lot-size awareness and simulated execution',
            trailing: AppStatusBadge(
              label: 'Demo Strategy',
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
              Wrap(
                spacing: AppSpacing.s8,
                runSpacing: AppSpacing.s8,
                children: [
                  for (final preset in _StrategyPreset.values)
                    ActionChip(
                      label: Text(preset.label),
                      onPressed: () => setState(() => _applyPreset(preset)),
                    ),
                ],
              ),
              const SizedBox(height: AppSpacing.s16),
              AppTextField(
                controller: _nameController,
                label: 'Strategy Name',
                isRequired: true,
                hintText: 'e.g. NIFTY Bull Call Spread',
                onChanged: (_) => setState(() {}),
              ),
              const SizedBox(height: AppSpacing.s12),
              AppTextField(
                controller: _descController,
                label: 'Strategy Description',
                isOptional: true,
                hintText: 'Notes on directional thesis and risk bounds',
                onChanged: (_) => setState(() {}),
              ),
              const SizedBox(height: AppSpacing.s12),
              LayoutBuilder(
                builder: (context, constraints) {
                  final isCompact = constraints.maxWidth < 560;
                  final underlyingField = AppDropdown<String>(
                    label: 'Underlying',
                    value: _underlying,
                    items: [
                      for (final u in _underlyings)
                        DropdownMenuItem<String>(
                          value: u,
                          child: Text('$u (Lot: ${_lotSizeFor(u)})'),
                        ),
                    ],
                    onChanged: (val) {
                      if (val != null) _switchUnderlying(val);
                    },
                  );
                  final expiryField = AppDropdown<String>(
                    label: 'Expiry',
                    value: _expiryDate,
                    items: [
                      for (final e in _expiries)
                        DropdownMenuItem<String>(value: e, child: Text(e)),
                    ],
                    onChanged: (val) {
                      if (val != null) _switchExpiry(val);
                    },
                  );
                  if (isCompact) {
                    return Column(
                      children: [
                        underlyingField,
                        const SizedBox(height: AppSpacing.s12),
                        expiryField,
                      ],
                    );
                  }
                  return Row(
                    children: [
                      Expanded(child: underlyingField),
                      const SizedBox(width: AppSpacing.s12),
                      Expanded(child: expiryField),
                    ],
                  );
                },
              ),
              const SizedBox(height: AppSpacing.s24),
              Row(
                children: [
                  Expanded(
                    child: Text(
                      'Strategy Legs (${_legs.length})',
                      style: theme.textTheme.titleMedium?.copyWith(
                        color: palette.textPrimary,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ),
                  AppButton(
                    text: 'Add Leg',
                    variant: AppButtonVariant.outlined,
                    size: AppButtonSize.small,
                    icon: const Icon(Icons.add_rounded),
                    enabled: _legs.length < 6,
                    onPressed: _addLeg,
                  ),
                ],
              ),
              const SizedBox(height: AppSpacing.s12),
              if (_legs.isEmpty)
                const AppEmptyState(
                  title: 'No Strategy Legs',
                  description: 'Add at least 2 legs or choose a preset above to build a strategy.',
                )
              else
                ListView.separated(
                  shrinkWrap: true,
                  physics: const NeverScrollableScrollPhysics(),
                  itemCount: _legs.length,
                  separatorBuilder: (_, _) =>
                      const SizedBox(height: AppSpacing.s12),
                  itemBuilder: (context, index) {
                    final leg = _legs[index];
                    return _StrategyLegCard(
                      leg: leg,
                      strikes: _strikesFor(_underlying),
                      palette: palette,
                      onChanged: (updated) => _updateLeg(index, updated),
                      onOptionChanged: (optType, strike) {
                        final ltp = _simulatedOptionPremium(
                          _underlying,
                          optType,
                          strike,
                        );
                        _updateLeg(
                          index,
                          leg.copyWith(
                            optionType: optType,
                            strikePrice: strike,
                            tradingSymbol: _optionSymbol(
                              _underlying,
                              _expiryDate,
                              strike,
                              optType,
                            ),
                            instrumentName:
                                '$_underlying ${strike.toInt()} ${optType.code}',
                            simulatedLtp: ltp,
                            limitPrice: leg.orderType.requiresLimitPrice
                                ? ltp
                                : leg.limitPrice,
                          ),
                        );
                      },
                      onRemove: () => _removeLeg(index),
                    );
                  },
                ),
              if (_showValidationErrors && validation.errors.isNotEmpty) ...[
                const SizedBox(height: AppSpacing.s16),
                AppFeedbackBanner(
                  title: 'Strategy Validation Issues',
                  message: validation.errors.join('\n'),
                  variant: AppFeedbackVariant.error,
                ),
              ],
              if (validation.warnings.isNotEmpty) ...[
                const SizedBox(height: AppSpacing.s12),
                AppFeedbackBanner(
                  title: 'Strategy Warnings',
                  message: validation.warnings.join('\n'),
                  variant: AppFeedbackVariant.warning,
                ),
              ],
              const SizedBox(height: AppSpacing.s16),
              AppDropdown<OrderSimulationOutcome>(
                label: 'Demo Strategy Execution Mode',
                helperText: 'Choose Partially Filled to inspect independent strategy vs leg statuses',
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
            ],
          ),
        ),
        const SizedBox(height: AppSpacing.s16),
        AppCard(
          header: const AppSectionHeader(
            title: 'Combined Strategy Summary & Risk',
            subtitle: 'Estimated premium, statutory charges, and mathematical expiry bounds (Demo)',
            trailing: AppStatusBadge(
              label: 'Estimate',
              variant: AppStatusVariant.neutral,
            ),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              AppInfoRow(
                label: analysis.isNetDebit
                    ? 'Estimated Net Debit'
                    : 'Estimated Net Credit',
                value: InrFormatter.format(analysis.netPremiumAmount),
              ),
              const AppDivider(),
              AppInfoRow(
                label: 'Maximum Profit (at expiry)',
                value: analysis.maxProfit != null
                    ? InrFormatter.format(analysis.maxProfit!)
                    : 'Unbounded / Not capped',
              ),
              const AppDivider(),
              AppInfoRow(
                label: 'Maximum Loss (at expiry)',
                value: analysis.maxLoss != null
                    ? InrFormatter.format(analysis.maxLoss!)
                    : 'Unbounded / Not capped',
              ),
              if (analysis.breakevens.isNotEmpty) ...[
                const AppDivider(),
                AppInfoRow(
                  label: 'Estimated Breakeven(s)',
                  value: analysis.breakevens
                      .map((b) => InrFormatter.format(b, includeSymbol: false))
                      .join(', '),
                ),
              ],
              const AppDivider(),
              AppInfoRow(
                label: 'Estimated Total Charges',
                value: InrFormatter.format(
                  analysis.estimatedCharges.totalCharges,
                ),
              ),
              const SizedBox(height: AppSpacing.s12),
              Container(
                padding: const EdgeInsets.all(AppSpacing.s12),
                decoration: BoxDecoration(
                  color: palette.surfaceSubtle,
                  borderRadius: AppRadius.mediumAll,
                  border: Border.all(color: palette.border),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'Risk Summary',
                      style: theme.textTheme.labelMedium?.copyWith(
                        color: palette.textPrimary,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      analysis.riskSummary,
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: palette.textSecondary,
                      ),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      analysis.calculationNote,
                      style: theme.textTheme.labelSmall?.copyWith(
                        color: palette.textMuted,
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(height: AppSpacing.s16),
              AppButton(
                text: selectionState.hasNoUsableAccounts
                    ? 'Connect Broker to Submit'
                    : 'Review Strategy',
                isFullWidth: true,
                enabled: !selectionState.hasNoUsableAccounts,
                onPressed: selectionState.hasNoUsableAccounts
                    ? null
                    : _reviewStrategy,
              ),
            ],
          ),
        ),
        const SizedBox(height: AppSpacing.s24),
        RelatedRecommendationsCard(
          title: 'Recommended Multi-Leg Strategies (Demo)',
          subtitle: 'Research-curated strategy ideas from WiseInvestor',
          recommendations: strategyRecommendations,
          onSelectRecommendation: widget.onSelectRecommendation,
        ),
      ],
    );
  }
}

class _StrategyLegCard extends StatefulWidget {
  const _StrategyLegCard({
    required this.leg,
    required this.strikes,
    required this.palette,
    required this.onChanged,
    required this.onOptionChanged,
    required this.onRemove,
  });

  final StrategyLegDraft leg;
  final List<double> strikes;
  final AppColorPalette palette;
  final ValueChanged<StrategyLegDraft> onChanged;
  final void Function(OptionType optionType, double strike) onOptionChanged;
  final VoidCallback onRemove;

  @override
  State<_StrategyLegCard> createState() => _StrategyLegCardState();
}

class _StrategyLegCardState extends State<_StrategyLegCard> {
  late final TextEditingController _limitController;
  late final TextEditingController _triggerController;

  String _formatPrice(double? value) =>
      value == null ? '' : value.toStringAsFixed(2);

  @override
  void initState() {
    super.initState();
    _limitController = TextEditingController(
      text: _formatPrice(widget.leg.limitPrice),
    );
    _triggerController = TextEditingController(
      text: _formatPrice(widget.leg.triggerPrice),
    );
  }

  @override
  void didUpdateWidget(covariant _StrategyLegCard oldWidget) {
    super.didUpdateWidget(oldWidget);
    final nextLimit = widget.leg.limitPrice;
    if (double.tryParse(_limitController.text.trim()) != nextLimit) {
      _limitController.text = _formatPrice(nextLimit);
    }
    final nextTrigger = widget.leg.triggerPrice;
    if (double.tryParse(_triggerController.text.trim()) != nextTrigger) {
      _triggerController.text = _formatPrice(nextTrigger);
    }
  }

  @override
  void dispose() {
    _limitController.dispose();
    _triggerController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final leg = widget.leg;
    final palette = widget.palette;
    final selectedStrike = widget.strikes.contains(leg.strikePrice)
        ? leg.strikePrice!
        : widget.strikes.first;
    final optType = leg.optionType ?? OptionType.ce;

    return Container(
      padding: const EdgeInsets.all(AppSpacing.s12),
      decoration: BoxDecoration(
        color: palette.surfaceSubtle,
        borderRadius: AppRadius.mediumAll,
        border: Border.all(color: palette.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  'Leg #${leg.legNumber} • ${leg.tradingSymbol} (${leg.totalQuantity} qty)',
                  style: theme.textTheme.labelLarge?.copyWith(
                    color: palette.textPrimary,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
              IconButton(
                icon: Icon(Icons.delete_outline, color: palette.textSecondary),
                tooltip: 'Remove leg ${leg.legNumber}',
                onPressed: widget.onRemove,
              ),
            ],
          ),
          const SizedBox(height: AppSpacing.s8),
          Wrap(
            spacing: AppSpacing.s8,
            runSpacing: AppSpacing.s8,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              for (final side in TradeSide.values)
                ChoiceChip(
                  label: Text(side.label),
                  selected: leg.side == side,
                  onSelected: (_) => widget.onChanged(leg.copyWith(side: side)),
                ),
              if (leg.isOption)
                for (final type in OptionType.values)
                  ChoiceChip(
                    label: Text(type.code),
                    selected: optType == type,
                    onSelected: (_) =>
                        widget.onOptionChanged(type, selectedStrike),
                  ),
              Text(
                'Sim. LTP: ${InrFormatter.format(leg.simulatedLtp)}',
                style: theme.textTheme.labelMedium?.copyWith(
                  color: palette.textSecondary,
                ),
              ),
            ],
          ),
          const SizedBox(height: AppSpacing.s12),
          LayoutBuilder(
            builder: (context, constraints) {
              final isCompact = constraints.maxWidth < 560;
              final strikeDropdown = leg.isOption
                  ? AppDropdown<double>(
                      label: 'Strike',
                      value: selectedStrike,
                      items: [
                        for (final s in widget.strikes)
                          DropdownMenuItem<double>(
                            value: s,
                            child: Text(s.toInt().toString()),
                          ),
                      ],
                      onChanged: (val) {
                        if (val != null) widget.onOptionChanged(optType, val);
                      },
                    )
                  : const SizedBox.shrink();

              final lotsDropdown = AppDropdown<int>(
                label: 'Lots (1 lot = ${leg.lotSize})',
                value: leg.lots.clamp(1, 10),
                items: [
                  for (var l = 1; l <= 10; l++)
                    DropdownMenuItem<int>(
                      value: l,
                      child: Text('$l lot (${l * leg.lotSize} qty)'),
                    ),
                ],
                onChanged: (val) {
                  if (val != null) widget.onChanged(leg.copyWith(lots: val));
                },
              );

              final orderTypeDropdown = AppDropdown<OrderType>(
                label: 'Order Type',
                value: leg.orderType,
                items: [
                  for (final ot in OrderType.values)
                    DropdownMenuItem<OrderType>(
                      value: ot,
                      child: Text(ot.code),
                    ),
                ],
                onChanged: (val) {
                  if (val != null) {
                    widget.onChanged(
                      leg.copyWith(
                        orderType: val,
                        limitPrice: val.requiresLimitPrice
                            ? (leg.limitPrice ?? leg.simulatedLtp)
                            : null,
                        clearLimitPrice: !val.requiresLimitPrice,
                        triggerPrice: val.requiresTriggerPrice
                            ? (leg.triggerPrice ?? leg.simulatedLtp)
                            : null,
                        clearTriggerPrice: !val.requiresTriggerPrice,
                      ),
                    );
                  }
                },
              );

              if (isCompact) {
                return Column(
                  children: [
                    if (leg.isOption) ...[
                      strikeDropdown,
                      const SizedBox(height: AppSpacing.s8),
                    ],
                    lotsDropdown,
                    const SizedBox(height: AppSpacing.s8),
                    orderTypeDropdown,
                  ],
                );
              }

              return Row(
                children: [
                  if (leg.isOption) ...[
                    Expanded(child: strikeDropdown),
                    const SizedBox(width: AppSpacing.s8),
                  ],
                  Expanded(child: lotsDropdown),
                  const SizedBox(width: AppSpacing.s8),
                  Expanded(child: orderTypeDropdown),
                ],
              );
            },
          ),
          if (leg.orderType.requiresLimitPrice ||
              leg.orderType.requiresTriggerPrice) ...[
            const SizedBox(height: AppSpacing.s8),
            Wrap(
              spacing: AppSpacing.s8,
              runSpacing: AppSpacing.s8,
              children: [
                if (leg.orderType.requiresLimitPrice)
                  SizedBox(
                    width: 180,
                    child: AppTextField(
                      controller: _limitController,
                      label: 'Limit Price',
                      prefixText: '₹ ',
                      hintText: leg.simulatedLtp.toStringAsFixed(2),
                      keyboardType: const TextInputType.numberWithOptions(
                        decimal: true,
                      ),
                      onChanged: (v) {
                        final parsed = double.tryParse(v.trim());
                        widget.onChanged(
                          leg.copyWith(
                            limitPrice: parsed,
                            clearLimitPrice: parsed == null,
                          ),
                        );
                      },
                    ),
                  ),
                if (leg.orderType.requiresTriggerPrice)
                  SizedBox(
                    width: 180,
                    child: AppTextField(
                      controller: _triggerController,
                      label: 'Trigger Price',
                      prefixText: '₹ ',
                      hintText: leg.simulatedLtp.toStringAsFixed(2),
                      keyboardType: const TextInputType.numberWithOptions(
                        decimal: true,
                      ),
                      onChanged: (v) {
                        final parsed = double.tryParse(v.trim());
                        widget.onChanged(
                          leg.copyWith(
                            triggerPrice: parsed,
                            clearTriggerPrice: parsed == null,
                          ),
                        );
                      },
                    ),
                  ),
              ],
            ),
          ],
        ],
      ),
    );
  }
}
