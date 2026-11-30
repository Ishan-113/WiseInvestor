import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/shared/components/components.dart';
import 'package:wise_investor/shared/themes/app_theme_foundation.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('AppCard Component Tests', () {
    testWidgets('renders child content, header, footer, and handles taps', (
      WidgetTester tester,
    ) async {
      var tapped = false;

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: AppCard(
              header: const Text('Card Header'),
              footer: const Text('Card Footer'),
              onTap: () => tapped = true,
              child: const Text('Card Body Content'),
            ),
          ),
        ),
      );

      expect(find.text('Card Header'), findsOneWidget);
      expect(find.text('Card Body Content'), findsOneWidget);
      expect(find.text('Card Footer'), findsOneWidget);

      await tester.tap(find.text('Card Body Content'));
      await tester.pump();

      expect(tapped, isTrue);
    });
  });

  group('AppPageHeader and AppSectionHeader Tests', () {
    testWidgets('renders page header title, subtitle, and actions across widths', (
      WidgetTester tester,
    ) async {
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SingleChildScrollView(
              child: Column(
                children: [
                  AppPageHeader(
                    title: 'Portfolios',
                    subtitle: 'Manage your active investment portfolios',
                    leading: const Icon(Icons.folder),
                    actions: [
                      AppButton(text: 'Add Portfolio', onPressed: () {}),
                    ],
                  ),
                  const SizedBox(height: 24),
                  const AppPageHeader(
                    title: 'Narrow Width Header',
                    subtitle: 'Responsive wrap test',
                    trailing: Icon(Icons.settings),
                  ),
                ],
              ),
            ),
          ),
        ),
      );

      expect(find.text('Portfolios'), findsOneWidget);
      expect(find.text('Manage your active investment portfolios'), findsOneWidget);
      expect(find.text('Add Portfolio'), findsOneWidget);
      expect(find.text('Narrow Width Header'), findsOneWidget);
    });

    testWidgets('renders section header title, subtitle, and trailing', (
      WidgetTester tester,
    ) async {
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: AppSectionHeader(
              title: 'Asset Allocation',
              subtitle: 'Distribution across equity and fixed income',
              trailing: TextButton(onPressed: () {}, child: const Text('View All')),
            ),
          ),
        ),
      );

      expect(find.text('Asset Allocation'), findsOneWidget);
      expect(find.text('Distribution across equity and fixed income'), findsOneWidget);
      expect(find.text('View All'), findsOneWidget);
    });
  });

  group('AppFinancialValue Component Tests', () {
    testWidgets('renders normal, positive, and negative states with prefix/suffix', (
      WidgetTester tester,
    ) async {
      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(
            body: Column(
              children: [
                AppFinancialValue(
                  label: 'Net Worth',
                  value: '1,250,400.00',
                  prefix: '\$',
                  suffix: ' USD',
                  supportingText: '+4.2% this month',
                  state: AppFinancialValueState.positive,
                ),
                AppFinancialValue(
                  label: 'Daily Loss',
                  value: '12,450.00',
                  prefix: '-\$',
                  state: AppFinancialValueState.negative,
                ),
              ],
            ),
          ),
        ),
      );

      expect(find.text('Net Worth'), findsOneWidget);
      expect(find.text('1,250,400.00'), findsOneWidget);
      expect(find.text('\$'), findsOneWidget);
      expect(find.text('-\$'), findsOneWidget);
      expect(find.text(' USD'), findsOneWidget);
      expect(find.text('+4.2% this month'), findsOneWidget);
      expect(find.text('12,450.00'), findsOneWidget);
    });
  });

  group('AppStatusBadge Component Tests', () {
    testWidgets('renders all semantic variants correctly', (
      WidgetTester tester,
    ) async {
      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(
            body: Column(
              children: [
                AppStatusBadge(label: 'Pending', variant: AppStatusVariant.neutral),
                AppStatusBadge(label: 'Active', variant: AppStatusVariant.success),
                AppStatusBadge(label: 'Review', variant: AppStatusVariant.warning),
                AppStatusBadge(label: 'Rejected', variant: AppStatusVariant.danger),
                AppStatusBadge(label: 'Info', variant: AppStatusVariant.info),
              ],
            ),
          ),
        ),
      );

      expect(find.text('Pending'), findsOneWidget);
      expect(find.text('Active'), findsOneWidget);
      expect(find.text('Review'), findsOneWidget);
      expect(find.text('Rejected'), findsOneWidget);
      expect(find.text('Info'), findsOneWidget);
    });
  });

  group('AppInfoRow Component Tests', () {
    testWidgets('renders label, value, description, and leading/trailing widgets', (
      WidgetTester tester,
    ) async {
      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(
            body: AppInfoRow(
              label: 'Account Number',
              value: 'ACC-998234-X',
              description: 'Primary institutional custody account',
              leading: Icon(Icons.account_balance),
              trailing: Icon(Icons.copy),
            ),
          ),
        ),
      );

      expect(find.text('Account Number'), findsOneWidget);
      expect(find.text('ACC-998234-X'), findsOneWidget);
      expect(find.text('Primary institutional custody account'), findsOneWidget);
      expect(find.byIcon(Icons.account_balance), findsOneWidget);
      expect(find.byIcon(Icons.copy), findsOneWidget);
    });
  });

  group('AppDivider and AppTooltip Tests', () {
    testWidgets('renders divider and tooltip wrapper', (
      WidgetTester tester,
    ) async {
      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(
            body: Column(
              children: [
                AppDivider(),
                AppTooltip(
                  message: 'Helpful explanation',
                  child: Icon(Icons.info),
                ),
              ],
            ),
          ),
        ),
      );

      expect(find.byType(Divider), findsOneWidget);
      expect(find.byType(Tooltip), findsOneWidget);
      expect(find.byIcon(Icons.info), findsOneWidget);
    });
  });

  group('Part 4B Theme Compatibility Tests', () {
    for (final brightness in [Brightness.light, Brightness.dark]) {
      final themeName = brightness == Brightness.light ? 'Light' : 'Dark';

      testWidgets('layout and information components render cleanly in $themeName theme', (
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
                    children: [
                      const AppPageHeader(
                        title: 'Dashboard Overview',
                        subtitle: 'Financial metrics and portfolio health',
                      ),
                      const AppDivider(),
                      AppCard(
                        child: Column(
                          children: [
                            const AppSectionHeader(
                              title: 'Summary',
                              subtitle: 'YTD performance',
                            ),
                            const SizedBox(height: 12),
                            const AppFinancialValue(
                              label: 'Total Portfolio Value',
                              value: '3,450,000.00',
                              prefix: '\$',
                              state: AppFinancialValueState.positive,
                            ),
                            const SizedBox(height: 12),
                            const AppInfoRow(
                              label: 'Status',
                              value: 'Verified',
                              trailing: AppStatusBadge(
                                label: 'Active',
                                variant: AppStatusVariant.success,
                              ),
                            ),
                            const AppTooltip(
                              message: 'Secure account status',
                              child: Text('Hover or tap for info'),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        );

        expect(find.text('Dashboard Overview'), findsOneWidget);
        expect(find.text('Total Portfolio Value'), findsOneWidget);
        expect(find.text('3,450,000.00'), findsOneWidget);
        expect(find.text('Verified'), findsOneWidget);
        expect(find.text('Active'), findsOneWidget);
      });
    }
  });
}
