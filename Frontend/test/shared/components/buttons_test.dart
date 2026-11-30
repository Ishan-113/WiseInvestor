import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/shared/components/buttons/app_button.dart';
import 'package:wise_investor/shared/components/buttons/app_icon_button.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('AppButton Component Tests', () {
    testWidgets('renders all button variants and fires callback when enabled', (
      WidgetTester tester,
    ) async {
      var tapped = false;

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: Column(
              children: [
                AppButton(
                  text: 'Primary Button',
                  variant: AppButtonVariant.primary,
                  onPressed: () => tapped = true,
                ),
                const AppButton(
                  text: 'Secondary Button',
                  variant: AppButtonVariant.secondary,
                ),
                const AppButton(
                  text: 'Outlined Button',
                  variant: AppButtonVariant.outlined,
                ),
                const AppButton(
                  text: 'Text Button',
                  variant: AppButtonVariant.text,
                ),
              ],
            ),
          ),
        ),
      );

      expect(find.text('Primary Button'), findsOneWidget);
      expect(find.text('Secondary Button'), findsOneWidget);
      expect(find.text('Outlined Button'), findsOneWidget);
      expect(find.text('Text Button'), findsOneWidget);

      await tester.tap(find.text('Primary Button'));
      await tester.pump();

      expect(tapped, isTrue);
    });

    testWidgets('disabled button does not invoke callback', (
      WidgetTester tester,
    ) async {
      var tapped = false;

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: AppButton(
              text: 'Disabled Button',
              enabled: false,
              onPressed: () => tapped = true,
            ),
          ),
        ),
      );

      await tester.tap(find.text('Disabled Button'));
      await tester.pump();

      expect(tapped, isFalse);
    });

    testWidgets('loading state displays progress indicator and prevents callback', (
      WidgetTester tester,
    ) async {
      var tapped = false;

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: AppButton(
              text: 'Loading Button',
              isLoading: true,
              onPressed: () => tapped = true,
            ),
          ),
        ),
      );

      expect(find.byType(CircularProgressIndicator), findsOneWidget);

      await tester.tap(find.text('Loading Button'));
      await tester.pump();

      expect(tapped, isFalse);
    });

    testWidgets('renders small, medium, and large sizes with icons', (
      WidgetTester tester,
    ) async {
      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(
            body: Column(
              children: [
                AppButton(
                  text: 'Small Button',
                  size: AppButtonSize.small,
                  icon: Icon(Icons.add),
                ),
                AppButton(
                  text: 'Medium Button',
                  size: AppButtonSize.medium,
                  icon: Icon(Icons.add),
                ),
                AppButton(
                  text: 'Large Button',
                  size: AppButtonSize.large,
                  trailingIcon: Icon(Icons.arrow_forward),
                ),
              ],
            ),
          ),
        ),
      );

      expect(find.text('Small Button'), findsOneWidget);
      expect(find.text('Medium Button'), findsOneWidget);
      expect(find.text('Large Button'), findsOneWidget);
      expect(find.byIcon(Icons.add), findsNWidgets(2));
      expect(find.byIcon(Icons.arrow_forward), findsOneWidget);
    });
  });

  group('AppIconButton Component Tests', () {
    testWidgets('renders standard and outlined variants and responds to taps', (
      WidgetTester tester,
    ) async {
      var tapped = false;

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: Row(
              children: [
                AppIconButton(
                  icon: const Icon(Icons.settings),
                  variant: AppIconButtonVariant.standard,
                  tooltip: 'Settings',
                  onPressed: () => tapped = true,
                ),
                const AppIconButton(
                  icon: Icon(Icons.filter_alt),
                  variant: AppIconButtonVariant.outlined,
                  tooltip: 'Filter',
                ),
              ],
            ),
          ),
        ),
      );

      expect(find.byIcon(Icons.settings), findsOneWidget);
      expect(find.byIcon(Icons.filter_alt), findsOneWidget);

      await tester.tap(find.byIcon(Icons.settings));
      await tester.pump();

      expect(tapped, isTrue);
    });

    testWidgets('disabled icon button does not invoke callback', (
      WidgetTester tester,
    ) async {
      var tapped = false;

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: AppIconButton(
              icon: const Icon(Icons.delete),
              enabled: false,
              onPressed: () => tapped = true,
            ),
          ),
        ),
      );

      await tester.tap(find.byIcon(Icons.delete));
      await tester.pump();

      expect(tapped, isFalse);
    });
  });
}
