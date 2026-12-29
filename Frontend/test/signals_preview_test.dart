import 'package:flutter_test/flutter_test.dart';

import '../tool/signals_preview.dart';

void main() {
  testWidgets('local preview shows AMAGI and opens a test-only review', (tester) async {
    await tester.pumpWidget(const SignalsPreview());
    await tester.pumpAndSettle();
    expect(find.text('AMAGI'), findsOneWidget);
    await tester.tap(find.text('Review & place trade'));
    await tester.pumpAndSettle();
    expect(find.text('Test order review'), findsOneWidget);
    expect(find.text('AMAGI · Test fixture only. No order will be submitted.'), findsOneWidget);
  });
}

