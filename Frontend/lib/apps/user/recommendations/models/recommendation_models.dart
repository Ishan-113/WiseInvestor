import 'package:flutter/foundation.dart';

/// Strategy directional classification matching Backend `Recommendation.StrategyType`.
enum RecommendationStrategyType {
  bullish('Bullish'),
  bearish('Bearish'),
  neutral('Neutral'),
  custom('Custom');

  const RecommendationStrategyType(this.label);

  final String label;
}

/// Asset category matching Backend `Recommendation.Category`.
enum RecommendationCategory {
  equity('Equity'),
  futures('Futures'),
  options('Options');

  const RecommendationCategory(this.label);

  final String label;
}

/// Risk level matching Backend `Recommendation.RiskLevel`.
enum RecommendationRiskLevel {
  low('Low Risk'),
  medium('Medium Risk'),
  high('High Risk');

  const RecommendationRiskLevel(this.label);

  final String label;
}

/// Holding horizon matching Backend `Recommendation.Validity`.
enum RecommendationValidity {
  intraday('Intraday'),
  swing('Swing'),
  positional('Positional');

  const RecommendationValidity(this.label);

  final String label;
}

/// Recommendation lifecycle status covering Backend (`ACTIVE`, `PUBLISHED`,
/// `PAUSED`, `CLOSED`, `CANCELLED`) and display lifecycle states (`expired`, `withdrawn`).
enum RecommendationStatus {
  active('Active'),
  published('Published'),
  completed('Completed'),
  expired('Expired'),
  withdrawn('Withdrawn'),
  paused('Paused');

  const RecommendationStatus(this.label);

  final String label;

  bool get isActionable =>
      this == RecommendationStatus.active ||
      this == RecommendationStatus.published;
}

/// Single leg within a WiseInvestor research recommendation, aligned with
/// Backend `RecommendationLegSerializer`.
@immutable
class RecommendationLegModel {
  const RecommendationLegModel({
    required this.legNumber,
    required this.tradingSymbol,
    required this.instrumentName,
    required this.exchangeCode,
    required this.transactionType,
    required this.productType,
    required this.quantityType,
    required this.recommendedQuantity,
    this.lotSize = 1,
    this.optionType,
    this.strikePrice,
    this.expiryDate,
    this.entryPriceMin,
    this.entryPriceMax,
    this.targetPrice,
    this.stopLossPrice,
    this.legStatus = 'ACTIVE',
    this.notes = '',
  });

  final int legNumber;
  final String tradingSymbol;
  final String instrumentName;
  final String exchangeCode;
  final String transactionType; // BUY / SELL
  final String productType; // CNC / MIS / NRML
  final String quantityType; // UNITS / LOTS
  final int recommendedQuantity;
  final int lotSize;
  final String? optionType; // CE / PE
  final double? strikePrice;
  final String? expiryDate;
  final double? entryPriceMin;
  final double? entryPriceMax;
  final double? targetPrice;
  final double? stopLossPrice;
  final String legStatus;
  final String notes;
}

/// WiseInvestor Admin/Research-maintained recommendation model (Demo Sample).
@immutable
class WiseRecommendation {
  const WiseRecommendation({
    required this.id,
    required this.recommendationCode,
    required this.title,
    required this.description,
    required this.rationale,
    required this.strategyType,
    required this.category,
    required this.underlyingSymbol,
    required this.exchangeCode,
    required this.riskLevel,
    required this.validity,
    required this.status,
    required this.publishedAt,
    required this.legs,
    this.expiryDate,
    this.entryZoneMin,
    this.entryZoneMax,
    this.targetValue,
    this.stopLossValue,
    this.estimatedCapital,
    this.riskNotes,
    this.closedAt,
    this.isSimulatedDemo = true,
  });

  final int id;
  final String recommendationCode;
  final String title;
  final String description;
  final String rationale;
  final RecommendationStrategyType strategyType;
  final RecommendationCategory category;
  final String underlyingSymbol;
  final String exchangeCode;
  final RecommendationRiskLevel riskLevel;
  final RecommendationValidity validity;
  final RecommendationStatus status;
  final DateTime publishedAt;
  final List<RecommendationLegModel> legs;
  final String? expiryDate;
  final double? entryZoneMin;
  final double? entryZoneMax;
  final double? targetValue;
  final double? stopLossValue;
  final double? estimatedCapital;
  final String? riskNotes;
  final DateTime? closedAt;
  final bool isSimulatedDemo;

  bool get isMultiLegStrategy => legs.length > 1;

  bool matchesInstrument(String symbol) {
    final normalized = symbol.trim().toUpperCase();
    if (underlyingSymbol.toUpperCase() == normalized) return true;
    return legs.any((leg) => leg.tradingSymbol.toUpperCase() == normalized);
  }
}
