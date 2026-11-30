import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:wise_investor/apps/admin/app/admin_app.dart';
import 'package:wise_investor/apps/admin/app/admin_theme.dart';
import 'package:wise_investor/apps/admin/navigation/admin_router.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/shared/themes/theme_controller.dart';
import 'package:wise_investor/shared/themes/theme_scope.dart';

import '../support/authenticated_bootstrap.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('AdminApp Theme Integration', () {
    testWidgets('AdminApp uses System mode when no preference exists', (
      WidgetTester tester,
    ) async {
      SharedPreferences.setMockInitialValues(<String, Object>{});

      await tester.pumpWidget(
        AdminApp(
          bootstrap: authenticatedBootstrap(
            AppFlavor.admin,
            roles: const <String>['ADMIN'],
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Admin App'), findsOneWidget);
      expect(find.text('WiseInvestor Admin Application'), findsOneWidget);
      expect(find.text('User App'), findsNothing);

      final materialApp = tester.widget<MaterialApp>(find.byType(MaterialApp));
      expect(materialApp.title, 'WiseInvestor Admin');
      expect(materialApp.themeMode, ThemeMode.system);
      expect(
        materialApp.theme?.colorScheme.primary,
        AdminTheme.light.colorScheme.primary,
      );
      expect(
        materialApp.darkTheme?.colorScheme.primary,
        AdminTheme.dark.colorScheme.primary,
      );
      expect(
        AdminTheme.light.colorScheme.primary,
        equals(UserTheme.light.colorScheme.primary),
      );
    });

    testWidgets(
      'AdminApp System mode uses dark theme when platform brightness is dark',
      (WidgetTester tester) async {
        SharedPreferences.setMockInitialValues(<String, Object>{});
        tester.platformDispatcher.platformBrightnessTestValue = Brightness.dark;
        addTearDown(tester.platformDispatcher.clearPlatformBrightnessTestValue);

        await tester.pumpWidget(
          AdminApp(
            bootstrap: authenticatedBootstrap(
              AppFlavor.admin,
              roles: const <String>['ADMIN'],
            ),
          ),
        );
        await tester.pumpAndSettle();

        final context = tester.element(
          find.text('WiseInvestor Admin Application'),
        );
        expect(Theme.of(context).brightness, Brightness.dark);
      },
    );

    testWidgets('AdminApp restores the saved Light preference', (
      WidgetTester tester,
    ) async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        ThemeController.preferenceKey: 'light',
      });

      await tester.pumpWidget(
        AdminApp(
          bootstrap: authenticatedBootstrap(
            AppFlavor.admin,
            roles: const <String>['ADMIN'],
          ),
        ),
      );
      await tester.pumpAndSettle();

      final materialApp = tester.widget<MaterialApp>(find.byType(MaterialApp));
      expect(materialApp.themeMode, ThemeMode.light);
    });

    testWidgets('AdminApp restores the saved Dark preference', (
      WidgetTester tester,
    ) async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        ThemeController.preferenceKey: 'dark',
      });

      await tester.pumpWidget(
        AdminApp(
          bootstrap: authenticatedBootstrap(
            AppFlavor.admin,
            roles: const <String>['ADMIN'],
          ),
        ),
      );
      await tester.pumpAndSettle();

      final materialApp = tester.widget<MaterialApp>(find.byType(MaterialApp));
      expect(materialApp.themeMode, ThemeMode.dark);
    });

    testWidgets(
      'changing ThemeController updates AdminApp MaterialApp themeMode and ThemeScope',
      (WidgetTester tester) async {
        final controller = ThemeController(initialMode: ThemeMode.system);
        addTearDown(controller.dispose);

        await tester.pumpWidget(
          AdminApp(
            bootstrap: authenticatedBootstrap(
              AppFlavor.admin,
              roles: const <String>['ADMIN'],
            ),
            themeController: controller,
          ),
        );
        await tester.pumpAndSettle();

        final context = tester.element(
          find.text('WiseInvestor Admin Application'),
        );
        expect(identical(ThemeScope.of(context), controller), isTrue);

        var materialApp = tester.widget<MaterialApp>(find.byType(MaterialApp));
        expect(materialApp.themeMode, ThemeMode.system);

        await controller.setThemeMode(ThemeMode.dark);
        await tester.pump();

        materialApp = tester.widget<MaterialApp>(find.byType(MaterialApp));
        expect(materialApp.themeMode, ThemeMode.dark);

        await controller.setThemeMode(ThemeMode.light);
        await tester.pump();

        materialApp = tester.widget<MaterialApp>(find.byType(MaterialApp));
        expect(materialApp.themeMode, ThemeMode.light);
      },
    );

    testWidgets(
      'replacing injected Controller A with Controller B updates app and isolates Controller A',
      (WidgetTester tester) async {
        final controllerA = ThemeController(initialMode: ThemeMode.light);
        final controllerB = ThemeController(initialMode: ThemeMode.dark);
        addTearDown(controllerA.dispose);
        addTearDown(controllerB.dispose);

        await tester.pumpWidget(
          AdminApp(
            bootstrap: authenticatedBootstrap(
              AppFlavor.admin,
              roles: const <String>['ADMIN'],
            ),
            themeController: controllerA,
          ),
        );
        await tester.pumpAndSettle();

        var materialApp = tester.widget<MaterialApp>(find.byType(MaterialApp));
        expect(materialApp.themeMode, ThemeMode.light);

        var context = tester.element(
          find.text('WiseInvestor Admin Application'),
        );
        expect(identical(ThemeScope.of(context), controllerA), isTrue);

        await tester.pumpWidget(
          AdminApp(
            bootstrap: authenticatedBootstrap(
              AppFlavor.admin,
              roles: const <String>['ADMIN'],
            ),
            themeController: controllerB,
          ),
        );
        await tester.pumpAndSettle();

        materialApp = tester.widget<MaterialApp>(find.byType(MaterialApp));
        expect(materialApp.themeMode, ThemeMode.dark);

        context = tester.element(find.text('WiseInvestor Admin Application'));
        expect(identical(ThemeScope.of(context), controllerB), isTrue);

        await controllerA.setThemeMode(ThemeMode.system);
        await tester.pump();

        materialApp = tester.widget<MaterialApp>(find.byType(MaterialApp));
        expect(materialApp.themeMode, ThemeMode.dark);

        await controllerB.setThemeMode(ThemeMode.light);
        await tester.pump();

        materialApp = tester.widget<MaterialApp>(find.byType(MaterialApp));
        expect(materialApp.themeMode, ThemeMode.light);
      },
    );

    testWidgets(
      'does not dispose externally injected controllers on replacement or unmount',
      (WidgetTester tester) async {
        final controllerA = ThemeController(initialMode: ThemeMode.light);
        final controllerB = ThemeController(initialMode: ThemeMode.dark);
        addTearDown(controllerA.dispose);
        addTearDown(controllerB.dispose);

        await tester.pumpWidget(
          AdminApp(
            bootstrap: authenticatedBootstrap(
              AppFlavor.admin,
              roles: const <String>['ADMIN'],
            ),
            themeController: controllerA,
          ),
        );
        await tester.pumpAndSettle();

        await tester.pumpWidget(
          AdminApp(
            bootstrap: authenticatedBootstrap(
              AppFlavor.admin,
              roles: const <String>['ADMIN'],
            ),
            themeController: controllerB,
          ),
        );
        await tester.pumpAndSettle();

        expect(() => controllerA.addListener(() {}), returnsNormally);

        await tester.pumpWidget(const SizedBox());

        expect(() => controllerB.addListener(() {}), returnsNormally);
      },
    );

    testWidgets('disposes internally owned controllers when unmounted', (
      WidgetTester tester,
    ) async {
      SharedPreferences.setMockInitialValues(<String, Object>{});

      await tester.pumpWidget(
        AdminApp(
          bootstrap: authenticatedBootstrap(
            AppFlavor.admin,
            roles: const <String>['ADMIN'],
          ),
        ),
      );
      await tester.pumpAndSettle();

      final context = tester.element(
        find.text('WiseInvestor Admin Application'),
      );
      final internalController = ThemeScope.of(context);

      await tester.pumpWidget(const SizedBox());

      expect(
        () => internalController.addListener(() {}),
        throwsA(isA<AssertionError>()),
      );
    });

    testWidgets(
      'disposes internally owned controller when replaced by injected controller',
      (WidgetTester tester) async {
        SharedPreferences.setMockInitialValues(<String, Object>{});

        await tester.pumpWidget(
          AdminApp(
            bootstrap: authenticatedBootstrap(
              AppFlavor.admin,
              roles: const <String>['ADMIN'],
            ),
          ),
        );
        await tester.pumpAndSettle();

        final context = tester.element(
          find.text('WiseInvestor Admin Application'),
        );
        final internalController = ThemeScope.of(context);

        final injectedController = ThemeController(initialMode: ThemeMode.dark);
        addTearDown(injectedController.dispose);

        await tester.pumpWidget(
          AdminApp(
            bootstrap: authenticatedBootstrap(
              AppFlavor.admin,
              roles: const <String>['ADMIN'],
            ),
            themeController: injectedController,
          ),
        );
        await tester.pumpAndSettle();

        expect(
          () => internalController.addListener(() {}),
          throwsA(isA<AssertionError>()),
        );
      },
    );

    testWidgets(
      'replacing un-injected controller while async initialization is pending prevents stale overwrite',
      (WidgetTester tester) async {
        SharedPreferences.setMockInitialValues(<String, Object>{});

        final completer = Completer<SharedPreferences>();
        ThemeController? createdInternalController;

        await tester.pumpWidget(
          AdminApp(
            bootstrap: authenticatedBootstrap(
              AppFlavor.admin,
              roles: const <String>['ADMIN'],
            ),
            preferencesLoader: () => completer.future,
            onThemeControllerCreated: (controller) {
              createdInternalController = controller;
            },
          ),
        );

        expect(createdInternalController, isNull);

        final injectedController = ThemeController(initialMode: ThemeMode.dark);
        addTearDown(injectedController.dispose);

        await tester.pumpWidget(
          AdminApp(
            bootstrap: authenticatedBootstrap(
              AppFlavor.admin,
              roles: const <String>['ADMIN'],
            ),
            themeController: injectedController,
          ),
        );

        completer.complete(await SharedPreferences.getInstance());
        await tester.pumpAndSettle();

        expect(createdInternalController, isNotNull);
        expect(
          () => createdInternalController!.addListener(() {}),
          throwsA(isA<AssertionError>()),
        );

        final context = tester.element(
          find.text('WiseInvestor Admin Application'),
        );
        expect(identical(ThemeScope.of(context), injectedController), isTrue);

        final materialApp = tester.widget<MaterialApp>(
          find.byType(MaterialApp),
        );
        expect(materialApp.themeMode, ThemeMode.dark);

        await injectedController.setThemeMode(ThemeMode.light);
        await tester.pump();
        final updatedApp = tester.widget<MaterialApp>(find.byType(MaterialApp));
        expect(updatedApp.themeMode, ThemeMode.light);
      },
    );

    testWidgets(
      'transitioning from injected to null then back to injected while async init is pending prevents stale overwrite',
      (WidgetTester tester) async {
        SharedPreferences.setMockInitialValues(<String, Object>{});

        final controllerA = ThemeController(initialMode: ThemeMode.light);
        final controllerB = ThemeController(initialMode: ThemeMode.dark);
        addTearDown(controllerA.dispose);
        addTearDown(controllerB.dispose);

        await tester.pumpWidget(
          AdminApp(
            bootstrap: authenticatedBootstrap(
              AppFlavor.admin,
              roles: const <String>['ADMIN'],
            ),
            themeController: controllerA,
          ),
        );
        await tester.pumpAndSettle();

        final completer = Completer<SharedPreferences>();
        ThemeController? createdInternalController;

        await tester.pumpWidget(
          AdminApp(
            bootstrap: authenticatedBootstrap(
              AppFlavor.admin,
              roles: const <String>['ADMIN'],
            ),
            preferencesLoader: () => completer.future,
            onThemeControllerCreated: (controller) {
              createdInternalController = controller;
            },
          ),
        );

        expect(createdInternalController, isNull);

        await tester.pumpWidget(
          AdminApp(
            bootstrap: authenticatedBootstrap(
              AppFlavor.admin,
              roles: const <String>['ADMIN'],
            ),
            themeController: controllerB,
          ),
        );

        completer.complete(await SharedPreferences.getInstance());
        await tester.pumpAndSettle();

        expect(createdInternalController, isNotNull);
        expect(
          () => createdInternalController!.addListener(() {}),
          throwsA(isA<AssertionError>()),
        );

        expect(() => controllerA.addListener(() {}), returnsNormally);

        final context = tester.element(
          find.text('WiseInvestor Admin Application'),
        );
        expect(identical(ThemeScope.of(context), controllerB), isTrue);

        final materialApp = tester.widget<MaterialApp>(
          find.byType(MaterialApp),
        );
        expect(materialApp.themeMode, ThemeMode.dark);
      },
    );

    testWidgets('AdminRouter handles unknown routes cleanly', (
      WidgetTester tester,
    ) async {
      final router = AdminRouter(
        config: AppConfig.fromEnvironment(flavor: AppFlavor.admin),
      );

      await tester.pumpWidget(
        MaterialApp(
          theme: AdminTheme.light,
          initialRoute: '/missing-route',
          onGenerateRoute: router.onGenerateRoute,
          onUnknownRoute: router.onUnknownRoute,
        ),
      );

      expect(
        find.text('Route not found in Admin App: /missing-route'),
        findsOneWidget,
      );
    });
  });
}
