import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/shared/components/components.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  final testNavItems = [
    const AppNavItem(id: 'home', label: 'Home', icon: Icons.home, badgeCount: 2),
    const AppNavItem(id: 'portfolio', label: 'Portfolio', icon: Icons.folder),
    const AppNavItem(id: 'settings', label: 'Settings', icon: Icons.settings, enabled: false),
  ];

  group('Navigation Components Tests', () {
    testWidgets('AppSidebarNav renders items, badges, and fires selection callback', (
      WidgetTester tester,
    ) async {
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
      expect(find.text('Header'), findsOneWidget);
      expect(find.text('Footer'), findsOneWidget);
      expect(find.text('2'), findsOneWidget); // badge count

      await tester.tap(find.text('Portfolio'));
      await tester.pump();

      expect(selectedId, 'portfolio');
    });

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
