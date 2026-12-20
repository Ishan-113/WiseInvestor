import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/recommendations/data/api_recommendation_repository.dart';
import 'package:wise_investor/apps/user/recommendations/screens/paper_calls.dart';

class _PaperRepo extends Fake implements ApiRecommendationRepository {
  final old = Completer<List<Map<String, dynamic>>>();
  int reads = 0;
  int orders = 0;
  final row = <String, dynamic>{
    'symbol': 'DEMO',
    'organization': 'Test',
    'id': 1,
    'note': 'Test',
    'entry_min': '100',
    'entry_max': '101',
    'target': '110',
    'stop': '98',
    'active': true,
  };

  @override
  Future<List<Map<String, dynamic>>> paperCalls() async {
    if (++reads == 2) return old.future;
    return [
      {...row, if (orders > 0) 'fill': '5 @ 101'},
    ];
  }

  @override
  Future<void> placePaper(int id) async {
    orders++;
  }
}

void main() {
  testWidgets('A stale refresh cannot overwrite a confirmed fill', (
    tester,
  ) async {
    final repo = _PaperRepo();
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: PaperCalls(repo: repo)),
      ),
    );
    await tester.pumpAndSettle();
    final dynamic feed = tester.state(find.byType(PaperCalls));
    final pending = feed.refresh() as Future<void>;
    await tester.tap(find.text('Place paper trade'));
    await tester.pumpAndSettle();
    repo.old.complete([repo.row]);
    await pending;
    await tester.pumpAndSettle();
    expect(repo.orders, 1);
    expect(find.textContaining('Paper fill'), findsOneWidget);
    expect(find.text('Place paper trade'), findsNothing);
    await tester.pumpWidget(const SizedBox.shrink());
  });
}
