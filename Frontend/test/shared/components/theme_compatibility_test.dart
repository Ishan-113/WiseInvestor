import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/shared/components/buttons/app_button.dart';
import 'package:wise_investor/shared/components/buttons/app_icon_button.dart';
import 'package:wise_investor/shared/components/inputs/app_password_text_field.dart';
import 'package:wise_investor/shared/components/inputs/app_search_text_field.dart';
import 'package:wise_investor/shared/components/inputs/app_text_field.dart';
import 'package:wise_investor/shared/components/selection/app_checkbox.dart';
import 'package:wise_investor/shared/components/selection/app_dropdown.dart';
import 'package:wise_investor/shared/components/selection/app_radio.dart';
import 'package:wise_investor/shared/components/selection/app_switch.dart';
import 'package:wise_investor/shared/themes/app_theme_foundation.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('Component Theme Compatibility Tests', () {
    for (final brightness in [Brightness.light, Brightness.dark]) {
      final themeName = brightness == Brightness.light ? 'Light' : 'Dark';

      testWidgets('all core interaction components render cleanly in $themeName theme', (
        WidgetTester tester,
      ) async {
        final theme = AppThemeFoundation.buildTheme(brightness: brightness);

        await tester.pumpWidget(
          MaterialApp(
            theme: theme,
            home: Scaffold(
              body: SingleChildScrollView(
                child: Padding(
                  padding: const EdgeInsets.all(16.0),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const AppButton(
                        text: 'Primary Button',
                        variant: AppButtonVariant.primary,
                      ),
                      const AppButton(
                        text: 'Secondary Button',
                        variant: AppButtonVariant.secondary,
                      ),
                      const AppButton(
                        text: 'Outlined Button',
                        variant: AppButtonVariant.outlined,
                      ),
                      const AppIconButton(
                        icon: Icon(Icons.notifications_outlined),
                      ),
                      const AppTextField(
                        label: 'Standard Input',
                        hintText: 'Type text here',
                      ),
                      const AppPasswordTextField(
                        label: 'Password Input',
                      ),
                      const AppSearchTextField(
                        hintText: 'Search portfolios...',
                      ),
                      const AppDropdown<String>(
                        label: 'Country',
                        value: 'US',
                        items: [
                          DropdownMenuItem(value: 'US', child: Text('United States')),
                          DropdownMenuItem(value: 'UK', child: Text('United Kingdom')),
                        ],
                      ),
                      const AppCheckbox(
                        value: true,
                        label: 'Remember Me',
                      ),
                      const AppRadio<int>(
                        value: 1,
                        groupValue: 1,
                        label: 'Option 1',
                      ),
                      const AppSwitch(
                        value: true,
                        label: 'Enable Notifications',
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        );

        expect(find.text('Primary Button'), findsOneWidget);
        expect(find.text('Standard Input'), findsOneWidget);
        expect(find.text('Password Input'), findsOneWidget);
        expect(find.text('United States'), findsOneWidget);
        expect(find.text('Remember Me'), findsOneWidget);
        expect(find.text('Enable Notifications'), findsOneWidget);
      });
    }
  });
}
