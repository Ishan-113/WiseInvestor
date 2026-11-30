import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:wise_investor/shared/themes/theme_controller.dart';
import 'package:wise_investor/shared/themes/theme_scope.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('ThemeController', () {
    test('first launch defaults to ThemeMode.system without writing a key',
        () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});

      final controller = await ThemeController.create();
      addTearDown(controller.dispose);

      expect(controller.themeMode, ThemeMode.system);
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

    test('invalid or unreadable preference falls back safely to system',
        () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        ThemeController.preferenceKey: 'invalid_value',
      });

      final invalidController = await ThemeController.create();
      addTearDown(invalidController.dispose);
      expect(invalidController.themeMode, ThemeMode.system);

      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString(ThemeController.preferenceKey), 'invalid_value');

      SharedPreferences.setMockInitialValues(<String, Object>{
        ThemeController.preferenceKey: 123,
      });
      final wrongTypeController = await ThemeController.create();
      addTearDown(wrongTypeController.dispose);
      expect(wrongTypeController.themeMode, ThemeMode.system);

      final failingController = await ThemeController.create(
        preferencesLoader: () => Future<SharedPreferences>.error(
          StateError('Storage unavailable'),
        ),
      );
      addTearDown(failingController.dispose);
      expect(failingController.themeMode, ThemeMode.system);

      await failingController.setThemeMode(ThemeMode.dark);
      expect(failingController.themeMode, ThemeMode.dark);
    });

    test('notifies listeners when mode changes', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      final controller = await ThemeController.create();
      addTearDown(controller.dispose);

      var notificationCount = 0;
      controller.addListener(() {
        notificationCount++;
      });

      await controller.setThemeMode(ThemeMode.dark);
      await controller.setThemeMode(ThemeMode.light);

      expect(notificationCount, 2);
    });

    test('re-selecting current mode does not notify or cause unnecessary writes',
        () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        ThemeController.preferenceKey: 'invalid_marker',
      });

      final controller = await ThemeController.create();
      addTearDown(controller.dispose);
      final prefs = await SharedPreferences.getInstance();

      var notificationCount = 0;
      controller.addListener(() {
        notificationCount++;
      });

      await controller.setThemeMode(ThemeMode.system);

      expect(notificationCount, 0);
      expect(prefs.getString(ThemeController.preferenceKey), 'invalid_marker');
    });
  });

  group('ThemeScope', () {
    testWidgets('exposes controller and rebuilds consumers on theme change', (
      WidgetTester tester,
    ) async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      final controller = await ThemeController.create();
      addTearDown(controller.dispose);

      ThemeController? resolvedViaOf;
      ThemeController? resolvedViaRead;
      var dependentBuilds = 0;
      var nonDependentBuilds = 0;

      await tester.pumpWidget(
        MaterialApp(
          home: ThemeScope(
            controller: controller,
            child: Column(
              children: <Widget>[
                Builder(
                  builder: (context) {
                    dependentBuilds++;
                    resolvedViaOf = ThemeScope.of(context);
                    final mode = ThemeScope.modeOf(context);
                    return Text('mode:${mode.name}');
                  },
                ),
                Builder(
                  builder: (context) {
                    nonDependentBuilds++;
                    resolvedViaRead = ThemeScope.read(context);
                    return const Text('static-child');
                  },
                ),
              ],
            ),
          ),
        ),
      );

      expect(identical(resolvedViaOf, controller), isTrue);
      expect(identical(resolvedViaRead, controller), isTrue);
      expect(find.text('mode:system'), findsOneWidget);
      expect(dependentBuilds, 1);
      expect(nonDependentBuilds, 1);

      await controller.setThemeMode(ThemeMode.dark);
      await tester.pump();

      expect(find.text('mode:dark'), findsOneWidget);
      expect(dependentBuilds, 2);
      expect(nonDependentBuilds, 1);

      await controller.setThemeMode(ThemeMode.light);
      await tester.pump();

      expect(find.text('mode:light'), findsOneWidget);
      expect(dependentBuilds, 3);
      expect(nonDependentBuilds, 1);
    });
  });
}
