import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/shared/components/layout/app_card.dart';

void main() {
  testWidgets('shared cards use frosted ink without per-card blur', (
    tester,
  ) async {
    for (final brightness in Brightness.values) {
      var tapped = false;
      await tester.pumpWidget(
        MaterialApp(
          theme: ThemeData(brightness: brightness),
          home: Scaffold(
            body: Column(
              children: [
                AppCard(
                  onTap: () => tapped = true,
                  child: const Text('Frosted card'),
                ),
                const AppCard(
                  backgroundColor: Color(0xFF123456),
                  child: Text('Solid card'),
                ),
              ],
            ),
          ),
        ),
      );
      final card = find.ancestor(
        of: find.text('Frosted card'),
        matching: find.byType(AppCard),
      );
      final solid = find.ancestor(
        of: find.text('Solid card'),
        matching: find.byType(AppCard),
      );
      expect(
        find.descendant(
          of: card,
          matching: find.byKey(const ValueKey('app-card-frosted-ink')),
        ),
        findsOneWidget,
      );
      expect(
        find.descendant(
          of: solid,
          matching: find.byKey(const ValueKey('app-card-frosted-ink')),
        ),
        findsNothing,
      );
      expect(
        find.descendant(of: card, matching: find.byType(BackdropFilter)),
        findsNothing,
      );
      await tester.tap(find.text('Frosted card'));
      expect(tapped, isTrue);
    }
  });

  testWidgets('high contrast keeps the shared card solid', (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        home: MediaQuery(
          data: const MediaQueryData(highContrast: true),
          child: const Scaffold(body: AppCard(child: Text('Readable card'))),
        ),
      ),
    );
    expect(find.byKey(const ValueKey('app-card-frosted-ink')), findsNothing);
    expect(find.text('Readable card'), findsOneWidget);
  });
}
