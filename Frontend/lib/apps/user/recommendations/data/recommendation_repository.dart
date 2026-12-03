import '../models/recommendation_models.dart';

/// Repository abstraction for WiseInvestor Admin/Research recommendations.
///
/// Future Backend Integration Boundary:
/// - `GET /api/v1/recommendations/` -> [fetchRecommendations]
/// - `GET /api/v1/recommendations/<id>/` -> [getById]
/// - `POST /api/v1/recommendations/<id>/execute/` -> future execution hook
abstract class RecommendationRepository {
  List<WiseRecommendation> getInitialRecommendations();

  Future<List<WiseRecommendation>> fetchRecommendations();

  Future<WiseRecommendation?> fetchById(int id) async => getById(id);

  List<WiseRecommendation> forInstrument(String symbol);

  List<WiseRecommendation> forStrategies();

  WiseRecommendation? getById(int id);
}

/// Deterministic mock repository supplying clearly labelled demonstration
/// research samples. Does not represent approved live financial advice.
class MockRecommendationRepository implements RecommendationRepository {
  const MockRecommendationRepository({this.simulatedDelay = Duration.zero});

  final Duration simulatedDelay;

  static final List<WiseRecommendation> _samples = <WiseRecommendation>[
    WiseRecommendation(
      isSimulatedDemo: true,
      id: 101,
      recommendationCode: 'REC-DEMO-101',
      title: 'Large-Cap Energy & Retail Momentum Idea',
      description: 'Positional equity thesis on RELIANCE above medium-term consolidation.',
      rationale: 'Demonstration rationale: Illustrates how research analysts publish an equity entry zone, target, and stop-loss with clear risk sizing.',
      strategyType: RecommendationStrategyType.bullish,
      category: RecommendationCategory.equity,
      underlyingSymbol: 'RELIANCE',
      exchangeCode: 'NSE',
      riskLevel: RecommendationRiskLevel.medium,
      validity: RecommendationValidity.positional,
      status: RecommendationStatus.active,
      publishedAt: DateTime(2026, 11, 29, 9, 30),
      entryZoneMin: 2920.00,
      entryZoneMax: 2955.00,
      targetValue: 3120.00,
      stopLossValue: 2845.00,
      estimatedCapital: 29485.00,
      riskNotes: 'Maintain strict stop-loss discipline. Positional thesis invalidated below ₹2,845.',
      legs: const <RecommendationLegModel>[
        RecommendationLegModel(
          legNumber: 1,
          tradingSymbol: 'RELIANCE',
          instrumentName: 'Reliance Industries Ltd.',
          exchangeCode: 'NSE',
          transactionType: 'BUY',
          productType: 'CNC',
          quantityType: 'UNITS',
          recommendedQuantity: 10,
          lotSize: 1,
          entryPriceMin: 2920.00,
          entryPriceMax: 2955.00,
          targetPrice: 3120.00,
          stopLossPrice: 2845.00,
          legStatus: 'ACTIVE',
          notes: 'Accumulate within entry range.',
        ),
      ],
    ),
    WiseRecommendation(
      isSimulatedDemo: true,
      id: 102,
      recommendationCode: 'REC-DEMO-102',
      title: 'NIFTY Bull Call Spread Strategy',
      description: 'Defined-risk 2-leg bullish vertical spread on NIFTY December expiry.',
      rationale: 'Demonstration rationale: Caps downside risk at net debit while participating in moderate upside toward 24,500.',
      strategyType: RecommendationStrategyType.bullish,
      category: RecommendationCategory.options,
      underlyingSymbol: 'NIFTY',
      exchangeCode: 'NFO',
      expiryDate: '2026-12-31',
      riskLevel: RecommendationRiskLevel.low,
      validity: RecommendationValidity.swing,
      status: RecommendationStatus.active,
      publishedAt: DateTime(2026, 11, 30, 10, 15),
      entryZoneMin: 115.00,
      entryZoneMax: 130.00,
      targetValue: 235.00,
      stopLossValue: 68.00,
      estimatedCapital: 9281.25,
      riskNotes: 'Maximum loss capped at net premium paid if NIFTY closes at or below 24,200 on expiry.',
      legs: const <RecommendationLegModel>[
        RecommendationLegModel(
          legNumber: 1,
          tradingSymbol: 'NIFTY26DEC24200CE',
          instrumentName: 'NIFTY Dec 24200 Call',
          exchangeCode: 'NFO',
          transactionType: 'BUY',
          productType: 'NRML',
          quantityType: 'LOTS',
          recommendedQuantity: 1,
          lotSize: 75,
          optionType: 'CE',
          strikePrice: 24200,
          expiryDate: '2026-12-31',
          entryPriceMin: 242.00,
          entryPriceMax: 252.00,
          legStatus: 'ACTIVE',
          notes: 'Long ATM call leg.',
        ),
        RecommendationLegModel(
          legNumber: 2,
          tradingSymbol: 'NIFTY26DEC24500CE',
          instrumentName: 'NIFTY Dec 24500 Call',
          exchangeCode: 'NFO',
          transactionType: 'SELL',
          productType: 'NRML',
          quantityType: 'LOTS',
          recommendedQuantity: 1,
          lotSize: 75,
          optionType: 'CE',
          strikePrice: 24500,
          expiryDate: '2026-12-31',
          entryPriceMin: 120.00,
          entryPriceMax: 128.00,
          legStatus: 'ACTIVE',
          notes: 'Short OTM call cap leg.',
        ),
      ],
    ),
    WiseRecommendation(
      isSimulatedDemo: true,
      id: 103,
      recommendationCode: 'REC-DEMO-103',
      title: 'IT Services Swing Accumulation',
      description: 'Swing equity setup on TCS supported by relative strength above 14-period EMA.',
      rationale: 'Demonstration rationale: Tracks steady large-cap IT demand recovery with favorable risk-reward.',
      strategyType: RecommendationStrategyType.bullish,
      category: RecommendationCategory.equity,
      underlyingSymbol: 'TCS',
      exchangeCode: 'NSE',
      riskLevel: RecommendationRiskLevel.low,
      validity: RecommendationValidity.swing,
      status: RecommendationStatus.published,
      publishedAt: DateTime(2026, 11, 28, 11, 0),
      entryZoneMin: 4075.00,
      entryZoneMax: 4125.00,
      targetValue: 4340.00,
      stopLossValue: 3960.00,
      estimatedCapital: 20560.00,
      riskNotes:
          'Review quarterly commentary risk before holding through earnings.',
      legs: const <RecommendationLegModel>[
        RecommendationLegModel(
          legNumber: 1,
          tradingSymbol: 'TCS',
          instrumentName: 'Tata Consultancy Services Ltd.',
          exchangeCode: 'NSE',
          transactionType: 'BUY',
          productType: 'CNC',
          quantityType: 'UNITS',
          recommendedQuantity: 5,
          lotSize: 1,
          entryPriceMin: 4075.00,
          entryPriceMax: 4125.00,
          targetPrice: 4340.00,
          stopLossPrice: 3960.00,
          legStatus: 'ACTIVE',
        ),
      ],
    ),
    WiseRecommendation(
      isSimulatedDemo: true,
      id: 104,
      recommendationCode: 'REC-DEMO-104',
      title: 'NIFTY Range-Bound Bear Call / Put Hedge',
      description: 'Conservative strangle hedge for sideways consolidation near resistance.',
      rationale: 'Demonstration rationale: Neutral-to-cautious sample showing how multi-leg risk notes and stop levels are presented.',
      strategyType: RecommendationStrategyType.neutral,
      category: RecommendationCategory.options,
      underlyingSymbol: 'NIFTY',
      exchangeCode: 'NFO',
      expiryDate: '2026-12-31',
      riskLevel: RecommendationRiskLevel.high,
      validity: RecommendationValidity.positional,
      status: RecommendationStatus.active,
      publishedAt: DateTime(2026, 11, 27, 14, 20),
      entryZoneMin: 285.00,
      entryZoneMax: 300.00,
      targetValue: 140.00,
      stopLossValue: 385.00,
      estimatedCapital: 135000.00,
      riskNotes: 'Short option legs carry elevated tail risk on sharp gap moves; monitor stop-loss closely.',
      legs: const <RecommendationLegModel>[
        RecommendationLegModel(
          legNumber: 1,
          tradingSymbol: 'NIFTY26DEC24500CE',
          instrumentName: 'NIFTY Dec 24500 Call',
          exchangeCode: 'NFO',
          transactionType: 'SELL',
          productType: 'NRML',
          quantityType: 'LOTS',
          recommendedQuantity: 1,
          lotSize: 75,
          optionType: 'CE',
          strikePrice: 24500,
          expiryDate: '2026-12-31',
          entryPriceMin: 120.00,
          entryPriceMax: 128.00,
          legStatus: 'ACTIVE',
        ),
        RecommendationLegModel(
          legNumber: 2,
          tradingSymbol: 'NIFTY26DEC24000PE',
          instrumentName: 'NIFTY Dec 24000 Put',
          exchangeCode: 'NFO',
          transactionType: 'SELL',
          productType: 'NRML',
          quantityType: 'LOTS',
          recommendedQuantity: 1,
          lotSize: 75,
          optionType: 'PE',
          strikePrice: 24000,
          expiryDate: '2026-12-31',
          entryPriceMin: 164.00,
          entryPriceMax: 172.00,
          legStatus: 'ACTIVE',
        ),
      ],
    ),
    WiseRecommendation(
      isSimulatedDemo: true,
      id: 105,
      recommendationCode: 'REC-DEMO-105',
      title: 'Private Banking Mean Reversion (Completed)',
      description:
          'Closed historical sample illustrating target achievement tracking.',
      rationale: 'Demonstration rationale: Shows closed research outcome separation from live user executions.',
      strategyType: RecommendationStrategyType.bullish,
      category: RecommendationCategory.equity,
      underlyingSymbol: 'ICICIBANK',
      exchangeCode: 'NSE',
      riskLevel: RecommendationRiskLevel.low,
      validity: RecommendationValidity.positional,
      status: RecommendationStatus.completed,
      publishedAt: DateTime(2026, 11, 10, 9, 45),
      closedAt: DateTime(2026, 11, 25, 15, 10),
      entryZoneMin: 1235.00,
      entryZoneMax: 1250.00,
      targetValue: 1300.00,
      stopLossValue: 1205.00,
      estimatedCapital: 24800.00,
      riskNotes: 'Closed after reaching target zone.',
      legs: const <RecommendationLegModel>[
        RecommendationLegModel(
          legNumber: 1,
          tradingSymbol: 'ICICIBANK',
          instrumentName: 'ICICI Bank Ltd.',
          exchangeCode: 'NSE',
          transactionType: 'BUY',
          productType: 'CNC',
          quantityType: 'UNITS',
          recommendedQuantity: 20,
          lotSize: 1,
          entryPriceMin: 1235.00,
          entryPriceMax: 1250.00,
          targetPrice: 1300.00,
          stopLossPrice: 1205.00,
          legStatus: 'CLOSED',
        ),
      ],
    ),
    WiseRecommendation(
      isSimulatedDemo: true,
      id: 106,
      recommendationCode: 'REC-DEMO-106',
      title: 'Banking Pullback Short Watch (Withdrawn)',
      description: 'Sample withdrawn recommendation demonstrating non-actionable status handling.',
      rationale: 'Demonstration rationale: Withdrawn after volatility regime shift prior to entry confirmation.',
      strategyType: RecommendationStrategyType.bearish,
      category: RecommendationCategory.equity,
      underlyingSymbol: 'HDFCBANK',
      exchangeCode: 'NSE',
      riskLevel: RecommendationRiskLevel.medium,
      validity: RecommendationValidity.intraday,
      status: RecommendationStatus.withdrawn,
      publishedAt: DateTime(2026, 11, 22, 10, 0),
      closedAt: DateTime(2026, 11, 22, 13, 15),
      entryZoneMin: 1730.00,
      entryZoneMax: 1740.00,
      targetValue: 1695.00,
      stopLossValue: 1758.00,
      riskNotes: 'Withdrawn by research desk; do not initiate new positions.',
      legs: const <RecommendationLegModel>[
        RecommendationLegModel(
          legNumber: 1,
          tradingSymbol: 'HDFCBANK',
          instrumentName: 'HDFC Bank Ltd.',
          exchangeCode: 'NSE',
          transactionType: 'SELL',
          productType: 'MIS',
          quantityType: 'UNITS',
          recommendedQuantity: 10,
          lotSize: 1,
          entryPriceMin: 1730.00,
          entryPriceMax: 1740.00,
          targetPrice: 1695.00,
          stopLossPrice: 1758.00,
          legStatus: 'CANCELLED',
        ),
      ],
    ),
  ];

  @override
  List<WiseRecommendation> getInitialRecommendations() =>
      List<WiseRecommendation>.unmodifiable(_samples);

  @override
  Future<List<WiseRecommendation>> fetchRecommendations() async {
    if (simulatedDelay > Duration.zero) {
      await Future<void>.delayed(simulatedDelay);
    }
    return getInitialRecommendations();
  }

  @override
  List<WiseRecommendation> forInstrument(String symbol) {
    return _samples
        .where((rec) => rec.matchesInstrument(symbol))
        .toList(growable: false);
  }

  @override
  List<WiseRecommendation> forStrategies() {
    return _samples
        .where(
          (rec) =>
              rec.isMultiLegStrategy ||
              rec.category == RecommendationCategory.options,
        )
        .toList(growable: false);
  }

  @override
  Future<WiseRecommendation?> fetchById(int id) async => getById(id);

  @override
  WiseRecommendation? getById(int id) {
    for (final rec in _samples) {
      if (rec.id == id) return rec;
    }
    return null;
  }
}

/// Production-path repository supplying an empty list when no research
/// recommendations are published on the backend.
class EmptyRecommendationRepository implements RecommendationRepository {
  const EmptyRecommendationRepository();

  @override
  List<WiseRecommendation> getInitialRecommendations() =>
      const <WiseRecommendation>[];

  @override
  Future<List<WiseRecommendation>> fetchRecommendations() async =>
      const <WiseRecommendation>[];

  @override
  List<WiseRecommendation> forInstrument(String symbol) =>
      const <WiseRecommendation>[];

  @override
  List<WiseRecommendation> forStrategies() => const <WiseRecommendation>[];

  @override
  Future<WiseRecommendation?> fetchById(int id) async => null;

  @override
  WiseRecommendation? getById(int id) => null;
}
