import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/shared/components/layout/app_card.dart';
import 'package:wise_investor/shared/themes/app_colors.dart';

void main() {
  for (final brightness in Brightness.values) {
    testWidgets(
      'cards retain solid surfaces and tap handling in ${brightness.name}',
      (tester) async {
        var tapped = false;
        const customColor = Color(0xFF123456);
        await tester.pumpWidget(
          MaterialApp(
            theme: ThemeData(brightness: brightness),
            home: Scaffold(
              body: Column(
                children: [
                  AppCard(
                    onTap: () => tapped = true,
                    borderRadius: const BorderRadiusDirectional.only(
                      topStart: Radius.circular(12),
                    ),
                    child: const Text('Default card'),
                  ),
                  const AppCard(
                    backgroundColor: customColor,
                    child: Text('Custom card'),
                  ),
                ],
              ),
            ),
          ),
        );
        Material materialFor(String label) => tester.widget<Material>(
          find.descendant(
            of: find.ancestor(
              of: find.text(label),
              matching: find.byType(AppCard),
            ),
            matching: find.byType(Material),
          ),
        );
        final palette = brightness == Brightness.dark
            ? AppColors.dark
            : AppColors.light;
        final material = materialFor('Default card');
        expect(material.color, palette.surface);
        expect(
          (material.shape! as RoundedRectangleBorder).side.color,
          palette.border,
        );
        expect(materialFor('Custom card').color, customColor);
        expect(find.byType(BackdropFilter), findsNothing);
        await tester.tap(find.text('Default card'));
        expect(tapped, isTrue);
      },
    );
  }
}
