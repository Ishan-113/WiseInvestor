import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:wise_investor/shared/themes/theme_controller.dart';
import 'package:wise_investor/shared/themes/theme_scope.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('ThemeController', () {
    test('first launch defaults to ThemeMode.dark without writing a key',
        () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});

      final controller = await ThemeController.create();
      addTearDown(controller.dispose);

      expect(controller.themeMode, ThemeMode.dark);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.containsKey(ThemeController.preferenceKey), isFalse);
    });

    test('saves light, dark, and system selections cleanly', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});

      final controller = await ThemeController.create();
      addTearDown(controller.dispose);
      final prefs = await SharedPreferences.getInstance();

      await controller.setThemeMode(ThemeMode.light);
      expect(controller.themeMode, ThemeMode.light);
      expect(prefs.getString(ThemeController.preferenceKey), 'light');

      await controller.setThemeMode(ThemeMode.dark);
      expect(controller.themeMode, ThemeMode.dark);
      expect(prefs.getString(ThemeController.preferenceKey), 'dark');

      await controller.setThemeMode(ThemeMode.system);
      expect(controller.themeMode, ThemeMode.system);
      expect(prefs.getString(ThemeController.preferenceKey), 'system');
    });

    test('restores saved light preference', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        ThemeController.preferenceKey: 'light',
      });

      final controller = await ThemeController.create();
      addTearDown(controller.dispose);

      expect(controller.themeMode, ThemeMode.light);
    });

    test('restores saved dark preference', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        ThemeController.preferenceKey: 'dark',
      });

      final controller = await ThemeController.create();
      addTearDown(controller.dispose);

      expect(controller.themeMode, ThemeMode.dark);
    });

    test('restores saved system preference', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        ThemeController.preferenceKey: 'system',
      });

      final controller = await ThemeController.create();
      addTearDown(controller.dispose);

      expect(controller.themeMode, ThemeMode.system);
    });

    test('invalid or unreadable preference falls back safely to dark',
        () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        ThemeController.preferenceKey: 'invalid_value',
      });

      final invalidController = await ThemeController.create();
      addTearDown(invalidController.dispose);
      expect(invalidController.themeMode, ThemeMode.dark);

      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString(ThemeController.preferenceKey), 'invalid_value');

      SharedPreferences.setMockInitialValues(<String, Object>{
        ThemeController.preferenceKey: 123,
      });
      final wrongTypeController = await ThemeController.create();
      addTearDown(wrongTypeController.dispose);
      expect(wrongTypeController.themeMode, ThemeMode.dark);

      final failingController = await ThemeController.create(
        preferencesLoader: () => Future<SharedPreferences>.error(
          StateError('Storage unavailable'),
        ),
      );
      addTearDown(failingController.dispose);
      expect(failingController.themeMode, ThemeMode.dark);

      await failingController.setThemeMode(ThemeMode.light);
      expect(failingController.themeMode, ThemeMode.light);
    });

    test('notifies listeners when mode changes', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      final controller = await ThemeController.create();
      addTearDown(controller.dispose);

      var notificationCount = 0;
      controller.addListener(() {
        notificationCount++;
      });

      await controller.setThemeMode(ThemeMode.light);
      await controller.setThemeMode(ThemeMode.dark);
      expect(notificationCount, 2);
    });

    test('disposed controller ignores state updates', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      final controller = await ThemeController.create();
      controller.dispose();

      await controller.setThemeMode(ThemeMode.light);
      expect(controller.themeMode, ThemeMode.dark);
    });

    testWidgets('ThemeScope provides mode and controller via context',
        (WidgetTester tester) async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      final controller = await ThemeController.create();
      addTearDown(controller.dispose);

      ThemeMode? capturedMode;
      ThemeController? capturedController;

      await tester.pumpWidget(
        ThemeScope(
          controller: controller,
          child: Builder(
            builder: (context) {
              capturedMode = ThemeScope.modeOf(context);
              capturedController = ThemeScope.of(context);
              return const SizedBox.shrink();
            },
          ),
        ),
      );

      expect(capturedMode, ThemeMode.dark);
      expect(capturedController, controller);
    });
  });
}
