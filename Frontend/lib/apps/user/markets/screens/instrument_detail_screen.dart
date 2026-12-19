import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../../recommendations/data/recommendation_repository.dart';
import '../../recommendations/data/suggestion_decision_repository.dart';
import '../../recommendations/models/recommendation_models.dart';
import '../../recommendations/widgets/related_recommendations_card.dart';
import '../../watchlist/data/watchlist_repository.dart';
import '../data/market_repository.dart';
import '../models/market_models.dart';
import '../widgets/candlestick_chart.dart';

/// Read-only Market Details screen with LTP, OHLC, Volume, Previous close,
/// candlestick charts across timeframes, Watchlist toggle, and Related
/// Researcher Suggestions.
class InstrumentDetailScreen extends StatefulWidget {
  const InstrumentDetailScreen({
    super.key,
    required this.instrument,
    required this.marketRepository,
    required this.watchlistRepository,
    required this.recommendationRepository,
    required this.onSelectRecommendation,
    this.decisionRepository,
    this.clock,
  });

  final MarketInstrument instrument;
  final MarketRepository marketRepository;
  final WatchlistRepository watchlistRepository;
  final RecommendationRepository recommendationRepository;
  final ValueChanged<WiseRecommendation> onSelectRecommendation;
  final SuggestionDecisionRepository? decisionRepository;
  final DateTime Function()? clock;

  @override
  State<InstrumentDetailScreen> createState() => _InstrumentDetailScreenState();
}

class _InstrumentDetailScreenState extends State<InstrumentDetailScreen> {
  ChartTimeframe _timeframe = ChartTimeframe.oneMonth;
  late InstrumentChartData _chartData;
  bool _isLoadingChart = false;
  int _chartRequestToken = 0;

  @override
  void initState() {
    super.initState();
    _chartData = widget.marketRepository.getChartData(
      widget.instrument.tradingSymbol,
      _timeframe,
    );
    _loadChartData(_timeframe);
  }

  Future<void> _loadChartData(ChartTimeframe timeframe) async {
    final token = ++_chartRequestToken;
    if (_chartData.candles.isEmpty) {
      setState(() => _isLoadingChart = true);
    }
    try {
      final fetched = await widget.marketRepository.fetchChartData(
        widget.instrument.tradingSymbol,
        timeframe,
      );
      if (!mounted || token != _chartRequestToken) return;
      setState(() {
        _chartData = fetched;
        _isLoadingChart = false;
      });
    } catch (_) {
      if (!mounted || token != _chartRequestToken) return;
      setState(() => _isLoadingChart = false);
    }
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
    _loadChartData(timeframe);
  }

  Future<void> _toggleWatchlist() async {
    try {
      await widget.watchlistRepository.toggleInstrument(
        widget.instrument.tradingSymbol,
      );
    } catch (_) {
      // Errors are surfaced via watchlistRepository.errorMessage.
    }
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
                  onPressed: _toggleWatchlist,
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
                ListenableBuilder(
                  listenable: widget.watchlistRepository,
                  builder: (context, _) {
                    final err = widget.watchlistRepository.errorMessage;
                    if (err == null) return const SizedBox.shrink();
                    return Padding(
                      padding: const EdgeInsets.only(bottom: AppSpacing.s16),
                      child: AppFeedbackBanner(
                        title: 'Watchlist Notice',
                        message: err,
                        variant: AppFeedbackVariant.warning,
                        onDismiss: widget.watchlistRepository.clearError,
                      ),
                    );
                  },
                ),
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
                              if (inst.isSimulated)
                                const AppStatusBadge(
                                  label: 'Simulated quote',
                                  variant: AppStatusVariant.warning,
                                )
                              else if (inst.provider != null)
                                AppStatusBadge(
                                  label: 'Feed: ${inst.provider}',
                                  variant: AppStatusVariant.info,
                                ),
                              if (inst.quoteStale)
                                const AppStatusBadge(
                                  label: 'Stale quote',
                                  variant: AppStatusVariant.warning,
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
                            inst.category == InstrumentCategory.equity
                                ? '${inst.tradingSymbol} • ${inst.sector} • Tick: ₹${inst.tickSize.toStringAsFixed(2)}'
                                : '${inst.tradingSymbol} • ${inst.sector} • Lot Size: ${inst.lotSize} • Tick: ₹${inst.tickSize.toStringAsFixed(2)}',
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
                            inst.hasQuote
                                ? InrFormatter.format(inst.lastPrice)
                                : InrFormatter.formatOrUnavailable(null),
                            style: AppTypography.financialNumber(
                              fontSize: 26,
                              fontWeight: FontWeight.w700,
                              color: palette.textPrimary,
                            ),
                          ),
                          const SizedBox(height: 2),
                          if (inst.hasDayChange)
                            AppGainLossIndicator(
                              text: changeText,
                              direction: inst.isPositive
                                  ? AppGainLossDirection.positive
                                  : AppGainLossDirection.negative,
                              fontSize: 13,
                            )
                          else if (!inst.hasQuote)
                            Text(
                              'Quote unavailable',
                              style: theme.textTheme.bodySmall?.copyWith(
                                color: palette.textSecondary,
                              ),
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
                                onPressed: _toggleWatchlist,
                              );
                            },
                          ),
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
                  isLoading: _isLoadingChart,
                ),
                const SizedBox(height: AppSpacing.s16),
                AppCard(
                  header: const AppSectionHeader(
                    title: 'Session OHLC & Volume Summary',
                  ),
                  child: Wrap(
                    spacing: AppSpacing.s24,
                    runSpacing: AppSpacing.s12,
                    children: [
                      _DetailMetric(
                        label: 'LTP',
                        value: inst.hasQuote
                            ? InrFormatter.format(inst.lastPrice)
                            : '—',
                      ),
                      _DetailMetric(
                        label: 'Open',
                        value: inst.hasQuote
                            ? InrFormatter.format(inst.openPrice)
                            : '—',
                      ),
                      _DetailMetric(
                        label: 'High',
                        value: inst.hasQuote
                            ? InrFormatter.format(inst.highPrice)
                            : '—',
                      ),
                      _DetailMetric(
                        label: 'Low',
                        value: inst.hasQuote
                            ? InrFormatter.format(inst.lowPrice)
                            : '—',
                      ),
                      _DetailMetric(
                        label: 'Prev. Close',
                        value: inst.hasQuote
                            ? InrFormatter.format(inst.previousClose)
                            : '—',
                      ),
                      if (inst.hasQuote && inst.volume > 0)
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
                      title: 'Technical Indicators',
                      subtitle:
                          'Calculated from ${indicators.timeframe.label} closing series',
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
                  title: 'Related Researcher Recommendations',
                  subtitle:
                      'Researcher-published recommendations associated with ${inst.tradingSymbol}',
                  recommendations: relatedRecommendations,
                  decisionRepository: widget.decisionRepository,
                  clock: widget.clock,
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
