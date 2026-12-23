import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:wise_investor/shared/components/components.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  final testNavItems = [
    const AppNavItem(
      id: 'home',
      label: 'Home',
      icon: Icons.home,
      badgeCount: 2,
    ),
    const AppNavItem(id: 'portfolio', label: 'Portfolio', icon: Icons.folder),
    const AppNavItem(
      id: 'settings',
      label: 'Settings',
      icon: Icons.settings,
      enabled: false,
    ),
  ];

  group('Navigation Components Tests', () {
    testWidgets(
      'AppSidebarNav renders items, badges, and fires selection callback',
      (WidgetTester tester) async {
        String? selectedId;

        await tester.pumpWidget(
          MaterialApp(
            home: Scaffold(
              body: SizedBox(
                width: 300,
                child: AppSidebarNav(
                  items: testNavItems,
                  selectedId: 'home',
                  onItemSelected: (id) => selectedId = id,
                  header: const Text('Header'),
                  footer: const Text('Footer'),
                ),
              ),
            ),
          ),
        );

        expect(find.text('Home'), findsOneWidget);
        expect(find.text('Portfolio'), findsOneWidget);
        expect(find.text('Settings'), findsOneWidget);
        expect(
          find.descendant(
            of: find.byType(AppSidebarNav),
            matching: find.byType(BackdropFilter),
          ),
          findsOneWidget,
        );
        expect(find.text('Header'), findsOneWidget);
        expect(find.text('Footer'), findsOneWidget);
        expect(find.text('2'), findsOneWidget); // badge count

        await tester.tap(find.text('Portfolio'));
        await tester.pump();

        expect(selectedId, 'portfolio');
      },
    );

    testWidgets('AppNavigationRailNav renders and fires selection callback', (
      WidgetTester tester,
    ) async {
      String? selectedId;

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SizedBox(
              width: 200,
              height: 600,
              child: AppNavigationRailNav(
                items: testNavItems,
                selectedId: 'home',
                onItemSelected: (id) => selectedId = id,
                extended: true,
              ),
            ),
          ),
        ),
      );

      expect(find.text('Home'), findsOneWidget);
      expect(find.text('Portfolio'), findsOneWidget);

      await tester.tap(find.text('Portfolio'));
      await tester.pump();

      expect(selectedId, 'portfolio');
    });

    testWidgets('AppBottomNav renders and fires selection callback', (
      WidgetTester tester,
    ) async {
      String? selectedId;

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            bottomNavigationBar: AppBottomNav(
              items: testNavItems,
              selectedId: 'home',
              onItemSelected: (id) => selectedId = id,
            ),
          ),
        ),
      );

      expect(find.text('Home'), findsOneWidget);
      expect(find.text('Portfolio'), findsOneWidget);

      await tester.tap(find.text('Portfolio'));
      await tester.pump();

      expect(selectedId, 'portfolio');
    });
  });

  group('Responsive Breakpoints and Layout Tests', () {
    test('AppBreakpoints correctly classifies screen widths', () {
      expect(AppBreakpoints.getScreenType(400), AppScreenType.mobile);
      expect(AppBreakpoints.getScreenType(599), AppScreenType.mobile);
      expect(AppBreakpoints.getScreenType(600), AppScreenType.tablet);
      expect(AppBreakpoints.getScreenType(800), AppScreenType.tablet);
      expect(AppBreakpoints.getScreenType(1023), AppScreenType.tablet);
      expect(AppBreakpoints.getScreenType(1024), AppScreenType.desktop);
      expect(AppBreakpoints.getScreenType(1400), AppScreenType.desktop);
    });

    testWidgets('AppResponsiveLayout adapts builders based on constraints', (
      WidgetTester tester,
    ) async {
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SizedBox(
              width: 400,
              height: 800,
              child: AppResponsiveLayout(
                mobileBuilder: (_) => const Text('Mobile View'),
                desktopBuilder: (_) => const Text('Desktop View'),
              ),
            ),
          ),
        ),
      );

      expect(find.text('Mobile View'), findsOneWidget);
      expect(find.text('Desktop View'), findsNothing);

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SizedBox(
              width: 1200,
              height: 800,
              child: AppResponsiveLayout(
                mobileBuilder: (_) => const Text('Mobile View'),
                desktopBuilder: (_) => const Text('Desktop View'),
              ),
            ),
          ),
        ),
      );

      expect(find.text('Mobile View'), findsNothing);
      expect(find.text('Desktop View'), findsOneWidget);
    });

    testWidgets('desktop sidebar control toggles the compact navigation rail', (
      WidgetTester tester,
    ) async {
      SharedPreferences.setMockInitialValues({});
      tester.view.physicalSize = const Size(1440, 900);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(
        MaterialApp(
          home: AppResponsiveNav(
            items: testNavItems,
            selectedId: 'home',
            onItemSelected: (_) {},
            appBar: AppBar(title: const Text('Trading')),
            body: const Center(child: Text('Main content')),
          ),
        ),
      );
      await tester.pumpAndSettle();

      final sidebar = find.byType(AppSidebarNav);
      expect(tester.getSize(sidebar).width, 260);
      final collapse = find.descendant(
        of: sidebar,
        matching: find.byTooltip('Collapse navigation'),
      );
      expect(collapse, findsOneWidget);
      expect(find.byIcon(Icons.menu_rounded), findsNothing);
      await tester.tap(collapse);
      await tester.pumpAndSettle();

      expect(tester.getSize(find.byType(AppSidebarNav)).width, 72);
      expect(find.byTooltip('Home'), findsOneWidget);
      expect(find.text('Main content'), findsOneWidget);

      expect(find.byIcon(Icons.trending_up_rounded), findsNothing);
      final expand = find.descendant(
        of: sidebar,
        matching: find.byTooltip('Expand navigation'),
      );
      expect(expand, findsOneWidget);
      await tester.tap(expand);
      await tester.pump(const Duration(milliseconds: 100));
      expect(tester.takeException(), isNull);
      await tester.pumpAndSettle();
      expect(tester.getSize(find.byType(AppSidebarNav)).width, 260);
    });

    testWidgets('configured compact default retains explicit user expansion', (
      tester,
    ) async {
      SharedPreferences.setMockInitialValues({});
      tester.view.physicalSize = const Size(1440, 900);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      Widget shell() => MaterialApp(
        home: AppResponsiveNav(
          items: testNavItems,
          selectedId: 'home',
          onItemSelected: (_) {},
          body: const Text('Main content'),
          defaultDesktopSidebarCollapsed: true,
        ),
      );
      await tester.pumpWidget(shell());
      await tester.pumpAndSettle();
      expect(tester.getSize(find.byType(AppSidebarNav)).width, 72);
      await tester.tap(find.byTooltip('Expand navigation'));
      await tester.pumpAndSettle();
      expect(tester.getSize(find.byType(AppSidebarNav)).width, 260);
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.pumpWidget(shell());
      await tester.pumpAndSettle();
      expect(tester.getSize(find.byType(AppSidebarNav)).width, 260);
      expect(tester.takeException(), isNull);
    });

    testWidgets('mobile hamburger opens drawer and selection closes it', (
      WidgetTester tester,
    ) async {
      SharedPreferences.setMockInitialValues({});
      tester.view.physicalSize = const Size(390, 844);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      String? selectedId;

      await tester.pumpWidget(
        MaterialApp(
          home: AppResponsiveNav(
            items: testNavItems,
            selectedId: 'home',
            onItemSelected: (id) => selectedId = id,
            appBar: AppBar(title: const Text('Trading')),
            body: const Center(child: Text('Main content')),
          ),
        ),
      );
      await tester.pumpAndSettle();

      await tester.tap(find.byTooltip('Open navigation menu'));
      await tester.pumpAndSettle();
      final drawerPortfolio = find.descendant(
        of: find.byType(Drawer),
        matching: find.text('Portfolio'),
      );
      expect(drawerPortfolio, findsOneWidget);

      await tester.tap(drawerPortfolio);
      await tester.pumpAndSettle();

      expect(selectedId, 'portfolio');
      expect(drawerPortfolio, findsNothing);
    });
  });

  group('ComponentGalleryScreen Tests', () {
    testWidgets('ComponentGalleryScreen renders successfully', (
      WidgetTester tester,
    ) async {
      await tester.pumpWidget(const ComponentGalleryScreen());
      await tester.pump();

      expect(find.text('Component Gallery'), findsWidgets);
      expect(find.text('Design System Gallery'), findsOneWidget);
    });
  });
}
