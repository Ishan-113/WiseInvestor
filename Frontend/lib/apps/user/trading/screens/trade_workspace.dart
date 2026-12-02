import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../markets/data/market_repository.dart';
import '../../markets/models/market_models.dart';
import '../../recommendations/data/recommendation_repository.dart';
import '../../recommendations/models/recommendation_models.dart';
import '../../shared/broker_boundary.dart';
import '../data/order_repository.dart';
import '../models/trading_models.dart';
import '../widgets/equity_trade_ticket.dart';
import '../widgets/strategy_builder_view.dart';

enum TradeModeTab {
  equity('Equity Order'),
  strategy('Multi-Leg Strategy');

  const TradeModeTab(this.label);

  final String label;
}

/// Trade workspace hosting Equity Buy/Sell and Multi-leg Strategy Builder.
class TradeWorkspace extends StatefulWidget {
  const TradeWorkspace({
    super.key,
    required this.marketRepository,
    required this.orderRepository,
    required this.recommendationRepository,
    required this.brokerGateway,
    required this.onSelectRecommendation,
    this.brokerRepository,
    this.initialTab = TradeModeTab.equity,
    this.initialInstrument,
    this.initialSide = TradeSide.buy,
    this.initialRecommendation,
    this.onViewOrders,
    this.onViewStrategyOrders,
  });

  final MarketRepository marketRepository;
  final OrderRepository orderRepository;
  final RecommendationRepository recommendationRepository;
  final BrokerGateway brokerGateway;
  final BrokerConnectionRepository? brokerRepository;
  final ValueChanged<WiseRecommendation> onSelectRecommendation;
  final TradeModeTab initialTab;
  final MarketInstrument? initialInstrument;
  final TradeSide initialSide;
  final WiseRecommendation? initialRecommendation;
  final VoidCallback? onViewOrders;
  final VoidCallback? onViewStrategyOrders;

  @override
  State<TradeWorkspace> createState() => _TradeWorkspaceState();
}

class _TradeWorkspaceState extends State<TradeWorkspace> {
  late TradeModeTab _activeTab;

  @override
  void initState() {
    super.initState();
    _activeTab = widget.initialTab;
  }

  @override
  void didUpdateWidget(covariant TradeWorkspace oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.initialTab != oldWidget.initialTab ||
        widget.initialInstrument != oldWidget.initialInstrument ||
        widget.initialRecommendation != oldWidget.initialRecommendation) {
      _activeTab = widget.initialTab;
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const AppFeedbackBanner(
          title: 'Simulated Trading Sandbox (Demo Only)',
          message: 'Orders and strategies submitted here are simulated locally for workflow testing and are NOT transmitted to Zerodha or any live broker.',
          variant: AppFeedbackVariant.info,
        ),
        const SizedBox(height: AppSpacing.s16),
        Wrap(
          spacing: AppSpacing.s8,
          runSpacing: AppSpacing.s8,
          children: [
            for (final tab in TradeModeTab.values)
              Semantics(
                button: true,
                selected: _activeTab == tab,
                label: 'Switch to ${tab.label}',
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
        if (_activeTab == TradeModeTab.equity)
          EquityTradeTicket(
            marketRepository: widget.marketRepository,
            orderRepository: widget.orderRepository,
            brokerGateway: widget.brokerGateway,
            brokerRepository: widget.brokerRepository,
            initialInstrument: widget.initialInstrument,
            initialSide: widget.initialSide,
            onViewOrders: widget.onViewOrders,
          )
        else
          StrategyBuilderView(
            orderRepository: widget.orderRepository,
            recommendationRepository: widget.recommendationRepository,
            onSelectRecommendation: widget.onSelectRecommendation,
            brokerRepository: widget.brokerRepository,
            brokerGateway: widget.brokerGateway,
            initialRecommendation: widget.initialRecommendation,
            onViewOrders: widget.onViewStrategyOrders ?? widget.onViewOrders,
          ),
      ],
    );
  }
}
