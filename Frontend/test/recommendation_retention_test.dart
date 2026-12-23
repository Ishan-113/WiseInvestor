import 'package:flutter_test/flutter_test.dart';
import 'package:wise_investor/apps/user/recommendations/models/recommendation_models.dart';

WiseRecommendation rec({
  DateTime? end,
  String? expiry,
  RecommendationStatus status = RecommendationStatus.published,
}) => WiseRecommendation(
  id: 1,
  recommendationCode: 'TEST',
  title: 'Test',
  description: '',
  rationale: '',
  strategyType: RecommendationStrategyType.bullish,
  category: RecommendationCategory.equity,
  underlyingSymbol: 'TEST',
  exchangeCode: 'NSE',
  riskLevel: RecommendationRiskLevel.medium,
  validity: RecommendationValidity.intraday,
  status: status,
  publishedAt: DateTime.utc(2026, 12, 1),
  legs: const [],
  entryEnd: end,
  expiryDate: expiry,
);

void main() {
  test('timestamp retention is exactly seven days', () {
    final expiry = DateTime.utc(2026, 12, 16, 4);
    final boundary = expiry.add(const Duration(days: 7));
    expect(
      rec(end: expiry)
          .isArchivedFromFeedAt(boundary.subtract(const Duration(seconds: 1))),
      isFalse,
    );
    expect(rec(end: expiry).isArchivedFromFeedAt(boundary), isTrue);
    expect(rec().isArchivedFromFeedAt(boundary), isFalse);
    expect(
      rec(
        end: expiry,
        status: RecommendationStatus.withdrawn,
      ).isArchivedFromFeedAt(boundary),
      isFalse,
    );
  });
  test('date-only expiry ends at IST midnight, earlier deadline wins', () {
    final boundary = DateTime.utc(2026, 12, 23, 18, 30);
    expect(
      rec(expiry: '2026-12-16')
          .isArchivedFromFeedAt(boundary.subtract(const Duration(seconds: 1))),
      isFalse,
    );
    expect(rec(expiry: '2026-12-16').isArchivedFromFeedAt(boundary), isTrue);
    expect(
      rec(
        expiry: '2026-12-16',
        end: boundary.add(const Duration(days: 1)),
      ).isArchivedFromFeedAt(boundary),
      isTrue,
    );
  });
}
