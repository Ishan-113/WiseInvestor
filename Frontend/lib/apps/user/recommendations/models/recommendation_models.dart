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
  completed('Closed'),
  expired('Expired'),
  withdrawn('Cancelled'),
  paused('Paused');

  const RecommendationStatus(this.label);

  final String label;

  bool get isActionable =>
      this == RecommendationStatus.active ||
      this == RecommendationStatus.published;
}

/// User decision on a researcher-published suggestion.
enum SuggestionDecisionType {
  accepted('Accepted'),
  declined('Declined');

  const SuggestionDecisionType(this.label);

  final String label;
}

/// Suggestion filter tabs on the Suggestions screen.
enum SuggestionFilter {
  all('All'),
  newSuggestions('New'),
  accepted('Accepted'),
  declined('Declined'),
  expired('Expired');

  const SuggestionFilter(this.label);

  final String label;
}

/// Resolved user-facing suggestion state combining backend lifecycle and user decision.
enum SuggestionEffectiveState {
  newSuggestion('New'),
  accepted('Accepted'),
  updated('Updated'),
  declined('Declined'),
  expired('Expired'),
  cancelled('Cancelled'),
  paused('Paused'),
  closed('Closed');

  const SuggestionEffectiveState(this.label);

  final String label;
}

/// Effective user-facing status of a strategy leg combining recommendation
/// lifecycle (expiry, cancellation, completion, pause) with stored leg state.
enum ResolvedLegStatus {
  active('ACTIVE'),
  pending('PENDING'),
  partiallyExecuted('PARTIALLY EXECUTED'),
  paused('PAUSED'),
  closed('CLOSED'),
  expired('EXPIRED'),
  cancelled('CANCELLED');

  const ResolvedLegStatus(this.label);

  final String label;
}

/// Persisted user decision record for a single suggestion.
@immutable
class UserSuggestionDecision {
  const UserSuggestionDecision({
    required this.recommendationId,
    required this.recommendationCode,
    required this.decision,
    required this.decidedAt,
    required this.acceptedVersion,
    required this.acceptedFingerprint,
    this.selectedBrokerAccountId,
    this.underlyingSymbol,
    this.title,
  });

  final int recommendationId;
  final String recommendationCode;
  final SuggestionDecisionType decision;
  final DateTime decidedAt;
  final int acceptedVersion;
  final String acceptedFingerprint;
  final String? selectedBrokerAccountId;
  final String? underlyingSymbol;
  final String? title;

  UserSuggestionDecision copyWith({
    SuggestionDecisionType? decision,
    DateTime? decidedAt,
    int? acceptedVersion,
    String? acceptedFingerprint,
    String? selectedBrokerAccountId,
    bool clearBrokerAccount = false,
  }) {
    return UserSuggestionDecision(
      recommendationId: recommendationId,
      recommendationCode: recommendationCode,
      decision: decision ?? this.decision,
      decidedAt: decidedAt ?? this.decidedAt,
      acceptedVersion: acceptedVersion ?? this.acceptedVersion,
      acceptedFingerprint: acceptedFingerprint ?? this.acceptedFingerprint,
      selectedBrokerAccountId: clearBrokerAccount
          ? null
          : (selectedBrokerAccountId ?? this.selectedBrokerAccountId),
      underlyingSymbol: underlyingSymbol,
      title: title,
    );
  }

  Map<String, dynamic> toJson() => <String, dynamic>{
    'recommendation_id': recommendationId,
    'recommendation_code': recommendationCode,
    'decision': decision.name,
    'decided_at': decidedAt.toIso8601String(),
    'accepted_version': acceptedVersion,
    'accepted_fingerprint': acceptedFingerprint,
    if (selectedBrokerAccountId != null)
      'selected_broker_account_id': selectedBrokerAccountId,
    if (underlyingSymbol != null) 'underlying_symbol': underlyingSymbol,
    if (title != null) 'title': title,
  };

  static UserSuggestionDecision? fromJson(Map<String, dynamic> json) {
    final idRaw = json['recommendation_id'];
    final id = idRaw is int ? idRaw : int.tryParse('$idRaw') ?? 0;
    if (id <= 0) return null;
    final decisionRaw = (json['decision'] ?? '')
        .toString()
        .trim()
        .toLowerCase();
    final decision = decisionRaw == 'declined'
        ? SuggestionDecisionType.declined
        : SuggestionDecisionType.accepted;
    final decidedAt =
        DateTime.tryParse((json['decided_at'] ?? '').toString()) ??
        DateTime.now();
    final versionRaw = json['accepted_version'];
    final version = versionRaw is int
        ? versionRaw
        : int.tryParse('$versionRaw') ?? 1;
    final brokerAcct = json['selected_broker_account_id']?.toString().trim();

    return UserSuggestionDecision(
      recommendationId: id,
      recommendationCode: (json['recommendation_code'] ?? 'REC-$id').toString(),
      decision: decision,
      decidedAt: decidedAt,
      acceptedVersion: version,
      acceptedFingerprint: (json['accepted_fingerprint'] ?? '').toString(),
      selectedBrokerAccountId: brokerAcct == null || brokerAcct.isEmpty
          ? null
          : brokerAcct,
      underlyingSymbol: json['underlying_symbol']?.toString(),
      title: json['title']?.toString(),
    );
  }
}

/// Single leg within a Intuvane research suggestion, aligned with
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

/// Researcher-published investment/trading suggestion model.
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
    this.version = 1,
    this.updatedAt,
    this.entryStart,
    this.entryEnd,
    this.expiryDate,
    this.entryZoneMin,
    this.entryZoneMax,
    this.targetValue,
    this.stopLossValue,
    this.estimatedCapital,
    this.capitalSource,
    this.capitalUpdatedAt,
    this.riskNotes,
    this.closedAt,
    this.legCount,
    this.investorDefinedQuantity = false,
    this.isHistorical = false,
    this.isLocked = false,
    this.isSimulatedDemo = false,
    this.hybridExecutionEnabled = false,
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
  final int version;
  final DateTime? updatedAt;
  final DateTime? entryStart;
  final DateTime? entryEnd;
  final String? expiryDate;
  final double? entryZoneMin;
  final double? entryZoneMax;
  final double? targetValue;
  final double? stopLossValue;
  final double? estimatedCapital;
  final String? capitalSource;
  final DateTime? capitalUpdatedAt;
  final String? riskNotes;
  final DateTime? closedAt;
  final int? legCount;
  final bool investorDefinedQuantity;
  final bool isHistorical;
  final bool isLocked;
  final bool isSimulatedDemo;
  final bool hybridExecutionEnabled;

  bool get isHybrid =>
      recommendationCode.toUpperCase().startsWith('V55-HYBRID-');

  int get resolvedLegCount => legs.isNotEmpty ? legs.length : (legCount ?? 0);

  bool get isMultiLegStrategy => resolvedLegCount > 1;

  bool get isCancelled => status == RecommendationStatus.withdrawn;

  double? get effectiveEntryMin {
    if (entryZoneMin != null) return entryZoneMin;
    if (legs.length == 1) return legs.first.entryPriceMin;
    return null;
  }

  double? get effectiveEntryMax {
    if (entryZoneMax != null) return entryZoneMax;
    if (legs.length == 1) return legs.first.entryPriceMax;
    return null;
  }

  double? get effectiveTarget {
    if (targetValue != null) return targetValue;
    if (legs.length == 1) return legs.first.targetPrice;
    return null;
  }

  double? get effectiveStopLoss {
    if (stopLossValue != null) return stopLossValue;
    if (legs.length == 1) return legs.first.stopLossPrice;
    return null;
  }

  /// Concise BUY / SELL direction summary derived from legs or strategy type.
  String get directionSummary {
    if (legs.isEmpty) {
      return switch (strategyType) {
        RecommendationStrategyType.bullish => 'BUY',
        RecommendationStrategyType.bearish => 'SELL',
        _ => strategyType.label,
      };
    }
    final sides = legs
        .map((leg) => leg.transactionType.trim().toUpperCase())
        .where((s) => s.isNotEmpty)
        .toSet();
    if (sides.length == 1) {
      return sides.first;
    }
    return 'BUY / SELL';
  }

  /// Deterministic parameter signature used to detect material researcher updates.
  String get parameterFingerprint {
    final buffer = StringBuffer()
      ..write('v$version|')
      ..write('${strategyType.name}|')
      ..write('${category.name}|')
      ..write('$underlyingSymbol|')
      ..write('${expiryDate ?? ''}|')
      ..write('${entryEnd?.toUtc().toIso8601String() ?? ''}|')
      ..write('${effectiveTarget ?? ''}|')
      ..write('${effectiveStopLoss ?? ''}|')
      ..write('${estimatedCapital ?? ''}');

    for (final leg in legs) {
      buffer
        ..write(';#${leg.legNumber}:')
        ..write('${leg.tradingSymbol}:')
        ..write('${leg.transactionType}:')
        ..write('${leg.productType}:')
        ..write('${leg.quantityType}:')
        ..write('${leg.recommendedQuantity}:')
        ..write('${leg.lotSize}:')
        ..write('${leg.optionType ?? ''}:')
        ..write('${leg.strikePrice ?? ''}:')
        ..write('${leg.expiryDate ?? ''}:')
        ..write('${leg.entryPriceMin ?? ''}-${leg.entryPriceMax ?? ''}:')
        ..write('${leg.targetPrice ?? ''}-${leg.stopLossPrice ?? ''}:')
        ..write(leg.legStatus);
    }
    return buffer.toString();
  }

  /// Evaluates expiration using backend `EXPIRED` status, `entryEnd`, or `expiryDate`.
  bool isExpiredAt(DateTime now) {
    if (status == RecommendationStatus.expired) return true;
    if (entryEnd != null && now.isAfter(entryEnd!)) return true;

    final rawExpiry = expiryDate?.trim();
    if (rawExpiry != null && rawExpiry.isNotEmpty) {
      final parsed = DateTime.tryParse(rawExpiry);
      if (parsed != null) {
        final isDateOnly = !rawExpiry.contains('T') && !rawExpiry.contains(' ');
        final deadline = isDateOnly
            ? DateTime(parsed.year, parsed.month, parsed.day, 23, 59, 59)
            : parsed;
        if (now.isAfter(deadline)) {
          return true;
        }
      }
    }
    return false;
  }

  /// Feed-only retention; this never deletes a recommendation or a trade.
  /// A date-only expiry ends at midnight IST after the stated expiry date.
  bool isArchivedFromFeedAt(DateTime now) {
    if (isCancelled) return false;
    DateTime? deadline = entryEnd;
    final rawExpiry = expiryDate?.trim();
    if (rawExpiry != null && rawExpiry.isNotEmpty) {
      final parsed = DateTime.tryParse(rawExpiry);
      if (parsed != null) {
        final dateOnly = !rawExpiry.contains('T') && !rawExpiry.contains(' ');
        final expiry = dateOnly
            ? DateTime.utc(
                parsed.year,
                parsed.month,
                parsed.day + 1,
              ).subtract(const Duration(hours: 5, minutes: 30))
            : parsed;
        if (deadline == null || expiry.isBefore(deadline)) deadline = expiry;
      }
    }
    // UI-only legacy EXPIRED status may lack an explicit entry/expiry date.
    // Use the last recorded update only if the backend provided it.
    if (deadline == null && status == RecommendationStatus.expired) {
      deadline = updatedAt;
    }
    return deadline != null &&
        !now.isBefore(deadline.add(const Duration(days: 7)));
  }

  bool isActionableAt(DateTime now) =>
      status.isActionable && !isExpiredAt(now) && !isCancelled && !isHistorical;

  String get displayTitle =>
      title.trim().isNotEmpty ? title.trim() : 'Untitled Recommendation';

  /// Derives the displayed leg status from terminal leg states, recommendation
  /// lifecycle (cancelled / expired / closed / paused), and stored leg status so
  /// an expired or cancelled recommendation never presents its legs as active.
  ResolvedLegStatus resolveLegStatus(RecommendationLegModel leg, DateTime now) {
    final raw = leg.legStatus.trim().toUpperCase();
    if (raw == 'CANCELLED' || raw == 'CANCELED' || raw == 'REJECTED') {
      return ResolvedLegStatus.cancelled;
    }
    if (raw == 'CLOSED' || raw == 'COMPLETED' || raw == 'FILLED') {
      return ResolvedLegStatus.closed;
    }

    if (isCancelled) {
      return ResolvedLegStatus.cancelled;
    }
    if (isExpiredAt(now)) {
      return ResolvedLegStatus.expired;
    }
    if (status == RecommendationStatus.completed) {
      return ResolvedLegStatus.closed;
    }
    if (status == RecommendationStatus.paused) {
      return ResolvedLegStatus.paused;
    }

    return switch (raw) {
      'PENDING' => ResolvedLegStatus.pending,
      'PARTIALLY_EXECUTED' ||
      'PARTIALLY EXECUTED' => ResolvedLegStatus.partiallyExecuted,
      'EXPIRED' => ResolvedLegStatus.expired,
      'PAUSED' => ResolvedLegStatus.paused,
      _ => ResolvedLegStatus.active,
    };
  }

  bool matchesInstrument(String symbol) {
    final normalized = symbol.trim().toUpperCase();
    if (underlyingSymbol.toUpperCase() == normalized) return true;
    return legs.any((leg) => leg.tradingSymbol.toUpperCase() == normalized);
  }
}
