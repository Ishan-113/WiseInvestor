import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/shared/components/inputs/app_password_text_field.dart';
import 'package:wise_investor/shared/components/inputs/app_search_text_field.dart';
import 'package:wise_investor/shared/components/inputs/app_text_field.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('AppTextField Component Tests', () {
    testWidgets('renders label, required indicator, helper text, and accepts text input', (
      WidgetTester tester,
    ) async {
      final controller = TextEditingController();
      addTearDown(controller.dispose);
      var textValue = '';

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: AppTextField(
              controller: controller,
              label: 'Email Address',
              isRequired: true,
              hintText: 'user@example.com',
              helperText: 'Enter your institutional email',
              onChanged: (val) => textValue = val,
            ),
          ),
        ),
      );

      expect(find.text('Email Address'), findsOneWidget);
      expect(find.text('*'), findsOneWidget);
      expect(find.text('user@example.com'), findsOneWidget);
      expect(find.text('Enter your institutional email'), findsOneWidget);

      await tester.enterText(find.byType(TextFormField), 'test@wiseinvestor.com');
      await tester.pump();

      expect(controller.text, 'test@wiseinvestor.com');
      expect(textValue, 'test@wiseinvestor.com');
    });

    testWidgets('errorText takes visual precedence over helperText', (
      WidgetTester tester,
    ) async {
      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(
            body: AppTextField(
              label: 'Username',
              helperText: 'Must be unique',
              errorText: 'Username already taken',
            ),
          ),
        ),
      );

      expect(find.text('Username already taken'), findsOneWidget);
      expect(find.text('Must be unique'), findsNothing);
    });

    testWidgets('AppTextField form validation evaluates invalid and valid input using GlobalKey<FormState>', (
      WidgetTester tester,
    ) async {
      final formKey = GlobalKey<FormState>();
      final controller = TextEditingController();
      addTearDown(controller.dispose);

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: Form(
              key: formKey,
              child: AppTextField(
                controller: controller,
                label: 'Required Field',
                validator: (val) {
                  if (val == null || val.isEmpty) {
                    return 'Field is required';
                  }
                  return null;
                },
              ),
            ),
          ),
        ),
      );

      // Validate empty field -> should fail
      expect(formKey.currentState!.validate(), isFalse);

      // Enter valid text and validate -> should pass
      await tester.enterText(find.byType(TextFormField), 'Valid Input');
      await tester.pump();

      expect(formKey.currentState!.validate(), isTrue);
    });

    testWidgets('does not dispose parent-supplied controller or focus node', (
      WidgetTester tester,
    ) async {
      final controller = TextEditingController(text: 'Initial');
      final focusNode = FocusNode();

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: AppTextField(
              controller: controller,
              focusNode: focusNode,
              label: 'Test Field',
            ),
          ),
        ),
      );

      // Unmount input field
      await tester.pumpWidget(const SizedBox());

      // Controller and focusNode must remain usable without throwing
      expect(controller.text, 'Initial');
      expect(() => controller.addListener(() {}), returnsNormally);
      expect(() => focusNode.addListener(() {}), returnsNormally);

      controller.dispose();
      focusNode.dispose();
    });
  });

  group('AppPasswordTextField Component Tests', () {
    testWidgets('obscures text by default and toggles visibility via suffix icon', (
      WidgetTester tester,
    ) async {
      final controller = TextEditingController(text: 'Secret123');
      addTearDown(controller.dispose);

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: AppPasswordTextField(
              controller: controller,
            ),
          ),
        ),
      );

      final editableText = tester.widget<EditableText>(find.byType(EditableText));
      expect(editableText.obscureText, isTrue);

      // Tap toggle button
      await tester.tap(find.byType(IconButton));
      await tester.pump();

      final updatedEditableText = tester.widget<EditableText>(find.byType(EditableText));
      expect(updatedEditableText.obscureText, isFalse);
    });
  });

  group('AppSearchTextField Component Tests', () {
    testWidgets('renders search icon and displays clear button when text is entered', (
      WidgetTester tester,
    ) async {
      final controller = TextEditingController();
      addTearDown(controller.dispose);
      var cleared = false;

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: AppSearchTextField(
              controller: controller,
              onCleared: () => cleared = true,
            ),
          ),
        ),
      );

      expect(find.byIcon(Icons.search_outlined), findsOneWidget);
      expect(find.byIcon(Icons.clear_outlined), findsNothing);

      await tester.enterText(find.byType(TextFormField), 'Portfolio A');
      await tester.pump();

      expect(find.byIcon(Icons.clear_outlined), findsOneWidget);

      // Tap clear button
      await tester.tap(find.byIcon(Icons.clear_outlined));
      await tester.pump();

      expect(controller.text, isEmpty);
      expect(cleared, isTrue);
      expect(find.byIcon(Icons.clear_outlined), findsNothing);
    });
  });
}
