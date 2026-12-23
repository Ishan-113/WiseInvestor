import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/recommendations/screens/v55_operations.dart';

void main() {
  for (final size in [const Size(390, 844), const Size(1280, 900)]) {
    testWidgets('shortlist and operations report at $size', (tester) async {
      tester.view.devicePixelRatio = 1;
      tester.view.physicalSize = size;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      String? requested;
      Future<Map<String, dynamic>> load(String? date) async {
        requested = date;
        return {
          'scanner': {
            'date': '2026-12-23',
            'status': 'complete',
            'checked': 2459,
            'counts': {'Scanned': 2459, 'Shortlisted': 3, 'Entered': 1},
            'signal_count': 1,
            'shortlist': [
              {
                'symbol': 'SFCTECH',
                'stage': 'Entered',
                'reason': 'Paper entry at 09:30 IST',
              },
              {
                'symbol': 'IREDA',
                'stage': 'Breakout',
                'reason': 'No breakout by 09:40 IST',
              },
              {
                'symbol': 'NATCOPHARM',
                'stage': 'Breakout',
                'reason': 'No breakout by 09:40 IST',
              },
            ],
            'groups': [
              {
                'stage': 'Breakout',
                'reason': 'No breakout by 09:40 IST',
                'count': 2,
                'symbols': ['IREDA', 'NATCOPHARM'],
              },
            ],
          },
          'readiness': {
            'backend': true,
            'configured': true,
            'scoped_session': false,
            'analyst_ready': true,
          },
          'signals': [],
          'lifecycle': {'executions': [], 'simulations': []},
          'report_saved': true,
          'report_generated_at': '2026-12-23T15:30:00+05:30',
        };
      }

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SingleChildScrollView(child: V55OperationsButton(load: load)),
          ),
        ),
      );
      await tester.pumpAndSettle();
      for (final symbol in ['SFCTECH', 'IREDA', 'NATCOPHARM']) {
        expect(find.text(symbol), findsNothing);
      }
      expect(find.text('Scanner health'), findsNothing);
      expect(find.text('Shortlist (3)'), findsNothing);
      await tester.tap(find.text('Trade details'));
      await tester.pumpAndSettle();
      expect(find.text('V55 trade lifecycle'), findsOneWidget);
      expect(find.text('Shortlisted stocks'), findsNothing);
      expect(find.text('No breakout by 09:40 IST'), findsNothing);
      expect(find.text('SFCTECH'), findsNothing);
      await tester.enterText(find.byType(TextField).first, '2026-12-22');
      await tester.tap(find.text('Load session'));
      await tester.pumpAndSettle();
      expect(requested, '2026-12-22');
      expect(tester.takeException(), isNull);
    });
  }
}
