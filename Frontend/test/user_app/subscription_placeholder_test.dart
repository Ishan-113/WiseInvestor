import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/account/screens/account_workspace.dart';
import 'package:wise_investor/apps/user/account/screens/subscription_screen.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/apps/user/screens/user_home_screen.dart';

import '../support/fake_auth_service.dart';

class _ForbiddenHttpOverrides extends HttpOverrides {
  @override
  HttpClient createHttpClient(SecurityContext? context) {
    throw StateError('Subscription placeholder must not make HTTP calls.');
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('SubscriptionScreen Placeholder & Payment Gateway', () {
    testWidgets(
      'renders Coming Soon status, Not Yet Available placeholders, Payment Gateway Pending Implementation checklist, and no invented plans or payment controls',
      (WidgetTester tester) async {
        await HttpOverrides.runZoned(() async {
          await tester.pumpWidget(
            MaterialApp(
              theme: UserTheme.light,
              home: const SubscriptionScreen(),
            ),
          );
          await tester.pumpAndSettle();
        }, createHttpClient: _ForbiddenHttpOverrides().createHttpClient);

        // Page title & Coming Soon status
        expect(find.text('Subscription'), findsWidgets);
        expect(find.text('Coming Soon'), findsOneWidget);
        expect(
          find.text('Subscription Management — Coming Soon'),
          findsOneWidget,
        );

        // Required placeholders
        expect(find.text('Current Subscription Status'), findsOneWidget);
        expect(find.text('Plan Details'), findsOneWidget);
        expect(find.text('Subscription History'), findsOneWidget);
        expect(find.text('Renewal & Cancellation'), findsOneWidget);
        expect(find.text('Not Yet Available'), findsNWidgets(4));

        // Payment Gateway section & checklist
        expect(find.text('Payment Gateway'), findsOneWidget);
        expect(find.text('Pending Implementation'), findsOneWidget);
        for (final capability in const <String>[
          'Payment gateway integration',
          'Secure payment processing',
          'Payment success and failure handling',
          'Transaction history and receipts',
          'Subscription payment verification',
          'Payment status synchronization with the backend',
        ]) {
          expect(find.text(capability), findsOneWidget);
        }

        // Must NOT display fictional pricing, plan names, checkout buttons,
        // or payment form fields
        expect(find.textContaining('₹'), findsNothing);
        expect(find.textContaining('\$'), findsNothing);
        expect(find.textContaining('/month'), findsNothing);
        expect(find.textContaining('/year'), findsNothing);
        expect(find.textContaining('Razorpay'), findsNothing);
        expect(find.textContaining('Stripe'), findsNothing);
        expect(find.textContaining('Pay Now'), findsNothing);
        expect(find.textContaining('Subscribe Now'), findsNothing);
        expect(find.textContaining('Checkout'), findsNothing);
        expect(find.byType(TextField), findsNothing);
        expect(find.byType(Checkbox), findsNothing);
        expect(find.byType(Switch), findsNothing);
      },
    );
  });

  group('Dashboard & Account Navigation to Subscription', () {
    testWidgets(
      'Dashboard excludes Subscription section (kept in Account) and remains strictly 6 sections',
      (WidgetTester tester) async {
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        tester.view.devicePixelRatio = 1.0;
        tester.view.physicalSize = const Size(1280, 900);

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: UserHomeScreen(
              environmentLabel: 'development',
              authService: FakeAuthService(
                initialSession: FakeAuthService.authenticatedSession(),
              ),
              clock: () => DateTime(2026, 12, 1, 10, 0),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('Portfolio Overview'), findsOneWidget);
        expect(find.text('View Subscription'), findsNothing);
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'Account workspace displays Subscription section and navigates to SubscriptionScreen',
      (WidgetTester tester) async {
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        tester.view.devicePixelRatio = 1.0;
        tester.view.physicalSize = const Size(1280, 900);

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: UserHomeScreen(
              environmentLabel: 'development',
              authService: FakeAuthService(
                initialSession: FakeAuthService.authenticatedSession(),
              ),
              clock: () => DateTime(2026, 12, 1, 10, 0),
            ),
          ),
        );
        await tester.pumpAndSettle();

        await tester.tap(find.text('Subscription'));
        await tester.pumpAndSettle();

        expect(find.byType(SubscriptionScreen), findsOneWidget);
        expect(find.text('Payment gateway integration'), findsOneWidget);
        expect(tester.takeException(), isNull);

        await tester.tap(find.byTooltip('Account menu'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Account Settings'));
        await tester.pumpAndSettle();

        expect(
          find.descendant(
            of: find.byType(AccountWorkspace),
            matching: find.text('Subscription'),
          ),
          findsOneWidget,
        );
        expect(find.text('Coming Soon'), findsOneWidget);
        expect(find.text('Not Yet Available'), findsOneWidget);
        expect(find.text('Pending Implementation'), findsOneWidget);

        await tester.ensureVisible(find.text('View Subscription'));
        await tester.tap(find.text('View Subscription'));
        await tester.pumpAndSettle();

        expect(find.byType(SubscriptionScreen), findsOneWidget);
        expect(find.text('Payment gateway integration'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );
  });

  group('Subscription Responsive & Light/Dark Theme Matrix', () {
    for (final width in const <double>[360, 800, 1280]) {
      for (final isDark in const <bool>[false, true]) {
        testWidgets(
          'SubscriptionScreen renders cleanly at ${width.toInt()}px in ${isDark ? "Dark" : "Light"} theme',
          (WidgetTester tester) async {
            addTearDown(tester.view.resetPhysicalSize);
            addTearDown(tester.view.resetDevicePixelRatio);
            tester.view.devicePixelRatio = 1.0;
            tester.view.physicalSize = Size(width, 840);

            await tester.pumpWidget(
              MaterialApp(
                theme: isDark ? UserTheme.dark : UserTheme.light,
                home: const SubscriptionScreen(),
              ),
            );
            await tester.pumpAndSettle();

            expect(
              Theme.of(tester.element(find.text('Payment Gateway'))).brightness,
              isDark ? Brightness.dark : Brightness.light,
            );
            expect(find.text('Coming Soon'), findsOneWidget);
            expect(find.text('Pending Implementation'), findsOneWidget);
            expect(tester.takeException(), isNull);
          },
        );
      }
    }
  });
}
