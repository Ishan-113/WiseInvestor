import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../recommendations/data/recommendation_repository.dart';
import '../../recommendations/data/suggestion_decision_repository.dart';
import '../../recommendations/models/recommendation_models.dart';
import '../../recommendations/widgets/related_recommendations_card.dart';
import '../../watchlist/data/watchlist_repository.dart';
import '../models/market_models.dart';

class InstrumentDetailScreen extends StatefulWidget {
  const InstrumentDetailScreen({
    super.key,
    required this.instrument,
    required this.watchlistRepository,
    required this.recommendationRepository,
    required this.onSelectRecommendation,
    this.decisionRepository,
    this.clock,
  });

  final MarketInstrument instrument;
  final WatchlistRepository watchlistRepository;
  final RecommendationRepository recommendationRepository;
  final ValueChanged<WiseRecommendation> onSelectRecommendation;
  final SuggestionDecisionRepository? decisionRepository;
  final DateTime Function()? clock;

  @override
  State<InstrumentDetailScreen> createState() => _InstrumentDetailScreenState();
}

class _InstrumentDetailScreenState extends State<InstrumentDetailScreen> {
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
                  child: Builder(
                    builder: (context) {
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
                          titleBlock,
                          const SizedBox(height: AppSpacing.s16),
                          actionButtons,
                        ],
                      );
                    },
                  ),
                ),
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
}
