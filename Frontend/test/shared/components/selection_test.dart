import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/shared/components/selection/app_checkbox.dart';
import 'package:wise_investor/shared/components/selection/app_dropdown.dart';
import 'package:wise_investor/shared/components/selection/app_radio.dart';
import 'package:wise_investor/shared/components/selection/app_switch.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('AppDropdown Component Tests', () {
    testWidgets('renders items and selects value', (
      WidgetTester tester,
    ) async {
      String? selectedValue = 'USD';

      await tester.pumpWidget(
        StatefulBuilder(
          builder: (context, setState) {
            return MaterialApp(
              home: Scaffold(
                body: AppDropdown<String>(
                  label: 'Currency',
                  value: selectedValue,
                  items: const [
                    DropdownMenuItem(value: 'USD', child: Text('US Dollar')),
                    DropdownMenuItem(value: 'EUR', child: Text('Euro')),
                    DropdownMenuItem(value: 'GBP', child: Text('British Pound')),
                  ],
                  onChanged: (val) {
                    setState(() {
                      selectedValue = val;
                    });
                  },
                ),
              ),
            );
          },
        ),
      );

      expect(find.text('Currency'), findsOneWidget);
      expect(find.text('US Dollar'), findsOneWidget);

      await tester.tap(find.text('US Dollar'));
      await tester.pumpAndSettle();

      await tester.tap(find.text('Euro').last);
      await tester.pumpAndSettle();

      expect(selectedValue, 'EUR');
    });

    testWidgets('AppDropdown form validation evaluates missing and valid selection using GlobalKey<FormState>', (
      WidgetTester tester,
    ) async {
      final formKey = GlobalKey<FormState>();
      String? selectedValue;

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: Form(
              key: formKey,
              child: AppDropdown<String>(
                label: 'Select Role',
                value: selectedValue,
                items: const [
                  DropdownMenuItem(value: 'Admin', child: Text('Admin')),
                  DropdownMenuItem(value: 'User', child: Text('User')),
                ],
                validator: (val) {
                  if (val == null || val.isEmpty) {
                    return 'Please select a role';
                  }
                  return null;
                },
                onChanged: (val) {
                  selectedValue = val;
                },
              ),
            ),
          ),
        ),
      );

      // Validate with no selection -> should fail
      expect(formKey.currentState!.validate(), isFalse);

      // Tap dropdown to open menu
      await tester.tap(find.byType(DropdownButtonFormField<String>));
      await tester.pumpAndSettle();

      // Select valid item and validate -> should pass
      await tester.tap(find.text('Admin').last);
      await tester.pumpAndSettle();

      expect(formKey.currentState!.validate(), isTrue);
    });
  });

  group('AppCheckbox Component Tests', () {
    testWidgets('toggles state when checkbox or label row is tapped', (
      WidgetTester tester,
    ) async {
      var isChecked = false;

      await tester.pumpWidget(
        StatefulBuilder(
          builder: (context, setState) {
            return MaterialApp(
              home: Scaffold(
                body: AppCheckbox(
                  value: isChecked,
                  label: 'Accept Terms',
                  helperText: 'Read policy document',
                  onChanged: (val) {
                    setState(() {
                      isChecked = val ?? false;
                    });
                  },
                ),
              ),
            );
          },
        ),
      );

      expect(find.text('Accept Terms'), findsOneWidget);
      expect(find.text('Read policy document'), findsOneWidget);

      await tester.tap(find.text('Accept Terms'));
      await tester.pumpAndSettle();

      expect(isChecked, isTrue);
    });

    testWidgets('disabled checkbox cannot be changed', (
      WidgetTester tester,
    ) async {
      var isChecked = false;

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: AppCheckbox(
              value: false,
              enabled: false,
              label: 'Disabled Checkbox',
              onChanged: (val) => isChecked = val ?? false,
            ),
          ),
        ),
      );

      await tester.tap(find.text('Disabled Checkbox'));
      await tester.pumpAndSettle();

      expect(isChecked, isFalse);
    });
  });

  group('AppRadio Component Tests', () {
    testWidgets('selects option when radio or label row is tapped', (
      WidgetTester tester,
    ) async {
      var selectedOption = 'monthly';

      await tester.pumpWidget(
        StatefulBuilder(
          builder: (context, setState) {
            return MaterialApp(
              home: Scaffold(
                body: Column(
                  children: [
                    AppRadio<String>(
                      value: 'monthly',
                      groupValue: selectedOption,
                      label: 'Monthly Payout',
                      onChanged: (val) {
                        setState(() {
                          selectedOption = val!;
                        });
                      },
                    ),
                    AppRadio<String>(
                      value: 'annually',
                      groupValue: selectedOption,
                      label: 'Annual Payout',
                      onChanged: (val) {
                        setState(() {
                          selectedOption = val!;
                        });
                      },
                    ),
                  ],
                ),
              ),
            );
          },
        ),
      );

      expect(find.text('Monthly Payout'), findsOneWidget);
      expect(find.text('Annual Payout'), findsOneWidget);

      await tester.tap(find.text('Annual Payout'));
      await tester.pumpAndSettle();

      expect(selectedOption, 'annually');
    });
  });

  group('AppSwitch Component Tests', () {
    testWidgets('toggles switch when row is tapped', (
      WidgetTester tester,
    ) async {
      var enabled = false;

      await tester.pumpWidget(
        StatefulBuilder(
          builder: (context, setState) {
            return MaterialApp(
              home: Scaffold(
                body: AppSwitch(
                  value: enabled,
                  label: 'Two-Factor Authentication',
                  subtitle: 'Require SMS or authenticator code',
                  onChanged: (val) {
                    setState(() {
                      enabled = val;
                    });
                  },
                ),
              ),
            );
          },
        ),
      );

      expect(find.text('Two-Factor Authentication'), findsOneWidget);

      await tester.tap(find.text('Two-Factor Authentication'));
      await tester.pumpAndSettle();

      expect(enabled, isTrue);
    });
  });
}
