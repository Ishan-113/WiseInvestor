import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/shared/components/components.dart';
import 'package:wise_investor/shared/themes/app_theme_foundation.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('AppDataTable Component Tests', () {
    testWidgets('renders columns, data cells, row taps, and empty state', (
      WidgetTester tester,
    ) async {
      var tappedRow = '';

      final columns = [
        const AppDataColumn(label: 'Symbol', flex: 1),
        const AppDataColumn(label: 'Price', numeric: true, flex: 1),
      ];

      final rows = [
        {'symbol': 'AAPL', 'price': '\$185.50'},
        {'symbol': 'MSFT', 'price': '\$420.00'},
      ];

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: AppDataTable<Map<String, String>>(
              columns: columns,
              rows: rows,
              onRowTap: (item) => tappedRow = item['symbol']!,
              cellBuilder: (context, item, rowIndex, columnIndex) {
                return Text(columnIndex == 0 ? item['symbol']! : item['price']!);
              },
            ),
          ),
        ),
      );

      expect(find.text('Symbol'), findsOneWidget);
      expect(find.text('Price'), findsOneWidget);
      expect(find.text('AAPL'), findsOneWidget);
      expect(find.text('\$185.50'), findsOneWidget);

      await tester.tap(find.text('AAPL'));
      await tester.pump();

      expect(tappedRow, 'AAPL');

      // Test empty state
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: AppDataTable<Map<String, String>>(
              columns: columns,
              rows: const [],
              emptyState: const Text('Custom Empty Table'),
              cellBuilder: (context, item, rowIndex, columnIndex) => const SizedBox(),
            ),
          ),
        ),
      );

      expect(find.text('Custom Empty Table'), findsOneWidget);
    });
  });

  group('AppGainLossIndicator Component Tests', () {
    testWidgets('renders positive, negative, and neutral states correctly', (
      WidgetTester tester,
    ) async {
      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(
            body: Column(
              children: [
                AppGainLossIndicator(
                  text: '+\$1,250.00 (+4.5%)',
                  direction: AppGainLossDirection.positive,
                  label: 'Daily Return',
                ),
                AppGainLossIndicator(
                  text: '-\$450.00 (-1.2%)',
                  direction: AppGainLossDirection.negative,
                ),
                AppGainLossIndicator(
                  text: '\$0.00 (0.0%)',
                  direction: AppGainLossDirection.neutral,
                ),
              ],
            ),
          ),
        ),
      );

      expect(find.text('Daily Return'), findsOneWidget);
      expect(find.text('+\$1,250.00 (+4.5%)'), findsOneWidget);
      expect(find.text('-\$450.00 (-1.2%)'), findsOneWidget);
      expect(find.text('\$0.00 (0.0%)'), findsOneWidget);
    });
  });

  group('Price and Percentage Display Tests', () {
    testWidgets('renders price and percentage components', (
      WidgetTester tester,
    ) async {
      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(
            body: Column(
              children: [
                AppPriceDisplay(
                  label: 'Share Price',
                  price: '185.50',
                  currencySymbol: '\$',
                  supportingText: 'Real-time NYSE',
                ),
                AppPercentageDisplay(
                  label: 'YTD Return',
                  percentage: '14.8',
                  isPositive: true,
                  supportingText: 'Outperforming S&P 500',
                ),
              ],
            ),
          ),
        ),
      );

      expect(find.text('Share Price'), findsOneWidget);
      expect(find.text('185.50'), findsOneWidget);
      expect(find.text('Real-time NYSE'), findsOneWidget);
      expect(find.text('YTD Return'), findsOneWidget);
      expect(find.text('+14.8%'), findsOneWidget);
      expect(find.text('Outperforming S&P 500'), findsOneWidget);
    });
  });

  group('Loading and Skeleton Component Tests', () {
    testWidgets('renders loading indicator with message and skeleton placeholders', (
      WidgetTester tester,
    ) async {
      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(
            body: Column(
              children: [
                AppLoadingIndicator(message: 'Fetching portfolio data...'),
                SizedBox(height: 16),
                AppSkeleton(width: 200, height: 24),
              ],
            ),
          ),
        ),
      );

      expect(find.byType(CircularProgressIndicator), findsOneWidget);
      expect(find.text('Fetching portfolio data...'), findsOneWidget);
      expect(find.byType(AppSkeleton), findsOneWidget);
    });
  });

  group('Empty and Error State Component Tests', () {
    testWidgets('renders empty state and error state with retry callback', (
      WidgetTester tester,
    ) async {
      var retried = false;

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: Column(
              children: [
                const AppEmptyState(
                  title: 'No Portfolios Found',
                  description: 'Create your first investment portfolio to begin.',
                ),
                AppErrorState(
                  title: 'Connection Failed',
                  description: 'Unable to reach servers.',
                  onRetry: () => retried = true,
                ),
              ],
            ),
          ),
        ),
      );

      expect(find.text('No Portfolios Found'), findsOneWidget);
      expect(find.text('Create your first investment portfolio to begin.'), findsOneWidget);
      expect(find.text('Connection Failed'), findsOneWidget);
      expect(find.text('Retry'), findsOneWidget);

      await tester.tap(find.text('Retry'));
      await tester.pump();

      expect(retried, isTrue);
    });
  });

  group('AppFeedbackBanner Component Tests', () {
    testWidgets('renders feedback banner variants and triggers dismiss', (
      WidgetTester tester,
    ) async {
      var dismissed = false;

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: AppFeedbackBanner(
              title: 'Success',
              message: 'Portfolio updated successfully.',
              variant: AppFeedbackVariant.success,
              onDismiss: () => dismissed = true,
            ),
          ),
        ),
      );

      expect(find.text('Success'), findsOneWidget);
      expect(find.text('Portfolio updated successfully.'), findsOneWidget);
      expect(find.byIcon(Icons.close_rounded), findsOneWidget);

      await tester.tap(find.byIcon(Icons.close_rounded));
      await tester.pump();

      expect(dismissed, isTrue);
    });
  });

  group('Part 4C Theme Compatibility Tests', () {
    for (final brightness in [Brightness.light, Brightness.dark]) {
      final themeName = brightness == Brightness.light ? 'Light' : 'Dark';

      testWidgets('financial data and feedback components render cleanly in $themeName theme', (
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
                      const AppFeedbackBanner(
                        message: 'Market is currently open.',
                        variant: AppFeedbackVariant.info,
                      ),
                      const SizedBox(height: 16),
                      const AppGainLossIndicator(
                        text: '+\$4,500.00',
                        direction: AppGainLossDirection.positive,
                      ),
                      const SizedBox(height: 16),
                      AppDataTable<String>(
                        columns: const [
                          AppDataColumn(label: 'Asset'),
                          AppDataColumn(label: 'Allocation', numeric: true),
                        ],
                        rows: const ['Equities', 'Fixed Income'],
                        cellBuilder: (context, item, rowIndex, colIndex) {
                          return Text(colIndex == 0 ? item : '${rowIndex == 0 ? 65 : 35}%');
                        },
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        );

        expect(find.text('Market is currently open.'), findsOneWidget);
        expect(find.text('+\$4,500.00'), findsOneWidget);
        expect(find.text('Equities'), findsOneWidget);
        expect(find.text('65%'), findsOneWidget);
      });
    }
  });
}
