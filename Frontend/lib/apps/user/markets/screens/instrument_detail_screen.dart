import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../../recommendations/data/recommendation_repository.dart';
import '../../recommendations/models/recommendation_models.dart';
import '../../recommendations/widgets/related_recommendations_card.dart';
import '../../trading/models/trading_models.dart';
import '../../watchlist/data/watchlist_repository.dart';
import '../data/market_repository.dart';
import '../models/market_models.dart';
import '../widgets/candlestick_chart.dart';

/// Full instrument analysis screen with simulated OHLC charts, technical
/// indicators, Watchlist toggle, Buy/Sell quick actions, and Recommendations.
class InstrumentDetailScreen extends StatefulWidget {
  const InstrumentDetailScreen({
    super.key,
    required this.instrument,
    required this.marketRepository,
    required this.watchlistRepository,
    required this.recommendationRepository,
    required this.onSelectRecommendation,
    this.onStartTrade,
  });

  final MarketInstrument instrument;
  final MarketRepository marketRepository;
  final WatchlistRepository watchlistRepository;
  final RecommendationRepository recommendationRepository;
  final ValueChanged<WiseRecommendation> onSelectRecommendation;
  final void Function(MarketInstrument instrument, TradeSide side)?
  onStartTrade;

  @override
  State<InstrumentDetailScreen> createState() => _InstrumentDetailScreenState();
}

class _InstrumentDetailScreenState extends State<InstrumentDetailScreen> {
  ChartTimeframe _timeframe = ChartTimeframe.oneMonth;
  late InstrumentChartData _chartData;

  @override
  void initState() {
    super.initState();
    _chartData = widget.marketRepository.getChartData(
      widget.instrument.tradingSymbol,
      _timeframe,
    );
  }

  void _selectTimeframe(ChartTimeframe timeframe) {
    if (_timeframe == timeframe) return;
    setState(() {
      _timeframe = timeframe;
      _chartData = widget.marketRepository.getChartData(
        widget.instrument.tradingSymbol,
        timeframe,
      );
    });
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final inst = widget.instrument;
    final seenRecIds = <int>{};
    final relatedRecommendations = <WiseRecommendation>[
      ...widget.recommendationRepository.forInstrument(inst.tradingSymbol),
      if (inst.category == InstrumentCategory.marketIndex &&
          inst.underlyingSymbol.toUpperCase() !=
              inst.tradingSymbol.toUpperCase())
        ...widget.recommendationRepository.forInstrument(inst.underlyingSymbol),
    ].where((rec) => seenRecIds.add(rec.id)).toList(growable: false);
    final indicators = _chartData.indicators;

    final changeText =
        '${InrFormatter.format(inst.changeAmount, signed: true)} (${InrFormatter.formatPercent(inst.changePercent)})';

    return Scaffold(
      appBar: AppBar(
        title: Text('${inst.tradingSymbol} (${inst.exchangeCode})'),
        actions: [
          ListenableBuilder(
            listenable: widget.watchlistRepository,
            builder: (context, _) {
              final watched = widget.watchlistRepository.isWatched(
                inst.tradingSymbol,
              );
              return Padding(
                padding: const EdgeInsets.only(right: AppSpacing.s8),
                child: AppIconButton(
                  icon: Icon(
                    watched
                        ? Icons.bookmark_rounded
                        : Icons.bookmark_border_rounded,
                  ),
                  variant: AppIconButtonVariant.outlined,
                  size: AppButtonSize.small,
                  tooltip: watched
                      ? 'Remove from watchlist'
                      : 'Add to watchlist',
                  semanticsLabel: watched
                      ? 'Remove ${inst.tradingSymbol} from watchlist'
                      : 'Add ${inst.tradingSymbol} to watchlist',
                  onPressed: () => widget.watchlistRepository.toggleInstrument(
                    inst.tradingSymbol,
                  ),
                ),
              );
            },
          ),
        ],
      ),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(AppSpacing.s16),
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 1040),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                const AppFeedbackBanner(
                  title: 'Simulated Market Quote (Demo)',
                  message: 'Prices, OHLC candles, and indicators shown here are deterministic demonstration values — not live exchange data.',
                  variant: AppFeedbackVariant.info,
                ),
                const SizedBox(height: AppSpacing.s16),
                AppCard(
                  child: LayoutBuilder(
                    builder: (context, constraints) {
                      final isCompact = constraints.maxWidth < 600;
                      final titleBlock = Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Wrap(
                            spacing: AppSpacing.s8,
                            runSpacing: AppSpacing.s4,
                            children: [
                              AppStatusBadge(
                                label: inst.exchangeCode,
                                variant: AppStatusVariant.info,
                              ),
                              AppStatusBadge(
                                label: inst.category.label,
                                variant: AppStatusVariant.neutral,
                              ),
                              AppStatusBadge(
                                label: 'Simulated Quote',
                                variant: AppStatusVariant.neutral,
                              ),
                            ],
                          ),
                          const SizedBox(height: AppSpacing.s8),
                          Text(
                            inst.name,
                            style: theme.textTheme.headlineSmall?.copyWith(
                              color: palette.textPrimary,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                          const SizedBox(height: 2),
                          Text(
                            '${inst.tradingSymbol} • ${inst.sector} • Lot Size: ${inst.lotSize} • Tick: ₹${inst.tickSize.toStringAsFixed(2)}',
                            style: theme.textTheme.bodySmall?.copyWith(
                              color: palette.textSecondary,
                            ),
                          ),
                        ],
                      );

                      final priceBlock = Column(
                        crossAxisAlignment: isCompact
                            ? CrossAxisAlignment.start
                            : CrossAxisAlignment.end,
                        children: [
                          Text(
                            InrFormatter.format(inst.lastPrice),
                            style: AppTypography.financialNumber(
                              fontSize: 26,
                              fontWeight: FontWeight.w700,
                              color: palette.textPrimary,
                            ),
                          ),
                          const SizedBox(height: 2),
                          AppGainLossIndicator(
                            text: changeText,
                            direction: inst.isPositive
                                ? AppGainLossDirection.positive
                                : AppGainLossDirection.negative,
                            fontSize: 13,
                          ),
                        ],
                      );

                      final actionButtons = Wrap(
                        spacing: AppSpacing.s8,
                        runSpacing: AppSpacing.s8,
                        children: [
                          ListenableBuilder(
                            listenable: widget.watchlistRepository,
                            builder: (context, _) {
                              final watched = widget.watchlistRepository
                                  .isWatched(inst.tradingSymbol);
                              return AppButton(
                                text: watched
                                    ? 'Remove Watchlist'
                                    : 'Add to Watchlist',
                                variant: AppButtonVariant.outlined,
                                size: AppButtonSize.small,
                                icon: Icon(
                                  watched
                                      ? Icons.bookmark_remove_outlined
                                      : Icons.bookmark_add_outlined,
                                ),
                                onPressed: () => widget.watchlistRepository
                                    .toggleInstrument(inst.tradingSymbol),
                              );
                            },
                          ),
                          if (widget.onStartTrade != null &&
                              inst.category !=
                                  InstrumentCategory.marketIndex) ...[
                            AppButton(
                              text: 'Buy (Demo)',
                              size: AppButtonSize.small,
                              onPressed: () {
                                Navigator.of(context).pop();
                                widget.onStartTrade!(inst, TradeSide.buy);
                              },
                            ),
                            AppButton(
                              text: 'Sell (Demo)',
                              variant: AppButtonVariant.secondary,
                              size: AppButtonSize.small,
                              onPressed: () {
                                Navigator.of(context).pop();
                                widget.onStartTrade!(inst, TradeSide.sell);
                              },
                            ),
                          ],
                        ],
                      );

                      return Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          if (isCompact) ...[
                            titleBlock,
                            const SizedBox(height: AppSpacing.s12),
                            priceBlock,
                          ] else
                            Row(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Expanded(child: titleBlock),
                                const SizedBox(width: AppSpacing.s16),
                                priceBlock,
                              ],
                            ),
                          const SizedBox(height: AppSpacing.s16),
                          actionButtons,
                        ],
                      );
                    },
                  ),
                ),
                const SizedBox(height: AppSpacing.s16),
                CandlestickChartWidget(
                  chartData: _chartData,
                  selectedTimeframe: _timeframe,
                  onTimeframeChanged: _selectTimeframe,
                ),
                const SizedBox(height: AppSpacing.s16),
                AppCard(
                  header: const AppSectionHeader(
                    title: 'Session OHLC & Market Depth Summary (Demo)',
                  ),
                  child: Wrap(
                    spacing: AppSpacing.s24,
                    runSpacing: AppSpacing.s12,
                    children: [
                      _DetailMetric(
                        label: 'Open',
                        value: InrFormatter.format(inst.openPrice),
                      ),
                      _DetailMetric(
                        label: 'High',
                        value: InrFormatter.format(inst.highPrice),
                      ),
                      _DetailMetric(
                        label: 'Low',
                        value: InrFormatter.format(inst.lowPrice),
                      ),
                      _DetailMetric(
                        label: 'Prev. Close',
                        value: InrFormatter.format(inst.previousClose),
                      ),
                      if (inst.volume > 0)
                        _DetailMetric(
                          label: 'Volume',
                          value: _formatVolume(inst.volume),
                        ),
                      if (inst.week52High != null)
                        _DetailMetric(
                          label: '52W High',
                          value: InrFormatter.format(inst.week52High!),
                        ),
                      if (inst.week52Low != null)
                        _DetailMetric(
                          label: '52W Low',
                          value: InrFormatter.format(inst.week52Low!),
                        ),
                    ],
                  ),
                ),
                if (indicators != null) ...[
                  const SizedBox(height: AppSpacing.s16),
                  AppCard(
                    header: AppSectionHeader(
                      title: 'Technical Indicators (Demo)',
                      subtitle:
                          'Calculated from simulated ${indicators.timeframe.label} closing series',
                      trailing: const AppStatusBadge(
                        label: '14-Period',
                        variant: AppStatusVariant.neutral,
                      ),
                    ),
                    child: Column(
                      children: [
                        AppInfoRow(
                          label: 'SMA (14)',
                          value: InrFormatter.format(indicators.sma14),
                        ),
                        const AppDivider(),
                        AppInfoRow(
                          label: 'EMA (14)',
                          value: InrFormatter.format(indicators.ema14),
                        ),
                        const AppDivider(),
                        AppInfoRow(
                          label: 'RSI (14)',
                          value:
                              '${indicators.rsi14.toStringAsFixed(2)} • ${indicators.rsiInterpretation}',
                        ),
                      ],
                    ),
                  ),
                ],
                const SizedBox(height: AppSpacing.s16),
                RelatedRecommendationsCard(
                  title: 'Related WiseInvestor Recommendations',
                  subtitle:
                      'Research ideas associated with ${inst.tradingSymbol} (Demo Sample)',
                  recommendations: relatedRecommendations,
                  onSelectRecommendation: widget.onSelectRecommendation,
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  String _formatVolume(int vol) {
    if (vol >= 10000000) {
      return '${(vol / 10000000).toStringAsFixed(2)} Cr';
    }
    if (vol >= 100000) {
      return '${(vol / 100000).toStringAsFixed(2)} L';
    }
    if (vol >= 1000) {
      return '${(vol / 1000).toStringAsFixed(1)} K';
    }
    return '$vol';
  }
}

class _DetailMetric extends StatelessWidget {
  const _DetailMetric({required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    return SizedBox(
      width: 130,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(
            label,
            style: theme.textTheme.labelSmall?.copyWith(
              color: palette.textSecondary,
            ),
          ),
          const SizedBox(height: 2),
          Text(
            value,
            style: AppTypography.financialNumber(
              fontSize: 15,
              fontWeight: FontWeight.w600,
              color: palette.textPrimary,
            ),
          ),
        ],
      ),
    );
  }
}
