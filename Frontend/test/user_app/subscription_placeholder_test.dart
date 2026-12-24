import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/account/screens/account_workspace.dart';
import 'package:wise_investor/apps/user/account/screens/subscription_screen.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/apps/user/screens/user_home_screen.dart';

import 'package:wise_investor/shared/components/components.dart';

import '../support/fake_auth_service.dart';

class _ForbiddenHttpOverrides extends HttpOverrides {
  @override
  HttpClient createHttpClient(SecurityContext? context) {
    throw StateError('Subscription plans preview must not make HTTP calls.');
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  testWidgets('Free can choose a higher tier but not reselect itself', (
    tester,
  ) async {
    String? selected;
    await tester.binding.setSurfaceSize(const Size(1280, 900));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(
      MaterialApp(
        home: SubscriptionScreen(
          selectedTier: 'FREE',
          onSelectTier: (tier) async {
            selected = tier;
          },
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Your selected tier: Free'), findsOneWidget);
    expect(find.text('Choose Free'), findsNothing);
    await tester.tap(
      find.descendant(
        of: find.byKey(const ValueKey('subscription-Gold')),
        matching: find.text('Make payment'),
      ),
    );
    await tester.pumpAndSettle();
    expect(selected, isNull);
    expect(find.text('Payment'), findsOneWidget);
    expect(find.text('INR 1000'), findsOneWidget);
    await tester.tap(find.text('Demo payment'));
    await tester.pumpAndSettle();
    expect(find.text('Demo payment gateway'), findsOneWidget);
    expect(selected, isNull);
    await tester.tap(find.text('Card'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Continue to payment details'));
    await tester.pumpAndSettle();
    expect(find.text('Card payment details'), findsOneWidget);
    expect(find.text('Card number'), findsOneWidget);
    expect(find.text('CVV'), findsOneWidget);
    expect(find.byType(TextField), findsNothing);
    await tester.tap(find.text('Use sample details'));
    await tester.pumpAndSettle();
    expect(selected, isNull);
    await tester.ensureVisible(find.text('Complete demo payment'));
    await tester.tap(find.text('Complete demo payment'));
    await tester.pumpAndSettle();
    expect(selected, 'GOLD');
  });
  testWidgets('Gold can upgrade Platinum; lower tiers have no tag or action', (
    tester,
  ) async {
    String? selected;
    await tester.binding.setSurfaceSize(const Size(1280, 900));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(
      MaterialApp(
        home: SubscriptionScreen(
          selectedTier: 'GOLD',
          onSelectTier: (tier) async {
            selected = tier;
          },
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Selected'), findsOneWidget);
    expect(find.text('Make payment'), findsOneWidget);
    expect(find.text('Coming Soon'), findsNothing);
    expect(find.text('Choose Free'), findsNothing);
    expect(find.text('Choose Silver'), findsNothing);
    await tester.tap(find.text('Make payment'));
    await tester.pumpAndSettle();
    expect(selected, isNull);
    expect(find.text('INR 1500'), findsOneWidget);
    await tester.tap(find.text('Cancel and choose another plan'));
    await tester.pumpAndSettle();
    expect(selected, isNull);
    expect(find.text('Your selected tier: Gold'), findsOneWidget);
    await tester.tap(find.text('Make payment'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Demo payment'));
    await tester.pumpAndSettle();
    expect(find.text('Demo payment gateway'), findsOneWidget);
    expect(selected, isNull);
    await tester.tap(find.text('Net banking'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Continue to payment details'));
    await tester.pumpAndSettle();
    expect(find.text('Net banking payment details'), findsOneWidget);
    expect(find.text('Bank'), findsOneWidget);
    expect(find.byType(TextField), findsNothing);
    await tester.tap(find.text('Use sample details'));
    await tester.pumpAndSettle();
    expect(selected, isNull);
    await tester.ensureVisible(find.text('Complete demo payment'));
    await tester.tap(find.text('Complete demo payment'));
    await tester.pumpAndSettle();
    expect(selected, 'PLATINUM');
  });

  group('Subscription plan previews', () {
    testWidgets('shows four plans without making HTTP calls', (tester) async {
      await HttpOverrides.runZoned(() async {
        await tester.pumpWidget(
          MaterialApp(theme: UserTheme.light, home: const SubscriptionScreen()),
        );
        await tester.pumpAndSettle();
      }, createHttpClient: _ForbiddenHttpOverrides().createHttpClient);

      expect(find.text('No static IP included'), findsOneWidget);
      expect(find.text('Free plan'), findsOneWidget);
      for (final name in ['Silver', 'Gold', 'Platinum']) {
        final card = find.byKey(ValueKey('subscription-$name'));
        expect(card, findsOneWidget);
        for (final label in [
          name,
          'INR ${name == 'Silver'
              ? 500
              : name == 'Gold'
              ? 1000
              : 1500}',
          'Portfolio dashboard',
          'Research and recommendations',
          'Strategy insights',
        ]) {
          expect(
            find.descendant(of: card, matching: find.text(label)),
            findsOneWidget,
          );
        }
      }
      expect(find.text('Coming Soon'), findsNothing);
      expect(find.text('Subscribe Now'), findsNothing);
      expect(find.text('Pay Now'), findsNothing);
      expect(find.byType(TextField), findsNothing);
      expect(tester.takeException(), isNull);
    });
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
        expect(find.text('Silver'), findsOneWidget);
        expect(find.text('Platinum'), findsOneWidget);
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
        expect(find.text('Silver'), findsOneWidget);
        expect(find.text('Platinum'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );
  });

  testWidgets(
    'signed-in subscription highlights the saved tier for the active membership',
    (tester) async {
      await tester.binding.setSurfaceSize(const Size(1280, 900));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final session = FakeAuthService.authenticatedSession();
      final auth = FakeAuthService(
        initialSession: session.copyWith(
          user: {
            ...session.user!,
            'organizations': [
              {
                'organization_slug': 'ainextech',
                'is_default': true,
                'signup_plan_tier': 'GOLD',
              },
              {
                'organization_slug': 'other',
                'is_default': false,
                'signup_plan_tier': 'PLATINUM',
              },
            ],
          },
        ),
      );
      addTearDown(auth.dispose);
      await tester.pumpWidget(
        MaterialApp(
          theme: UserTheme.light,
          home: UserHomeScreen(
            environmentLabel: 'development',
            authService: auth,
          ),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('Subscription'));
      await tester.pumpAndSettle();
      expect(find.text('Your selected tier: Gold'), findsOneWidget);
      expect(
        find.descendant(
          of: find.byKey(const ValueKey('subscription-Gold')),
          matching: find.text('Selected'),
        ),
        findsOneWidget,
      );
      expect(
        find.descendant(
          of: find.byKey(const ValueKey('subscription-Platinum')),
          matching: find.text('Selected'),
        ),
        findsNothing,
      );
    },
  );

  testWidgets(
    'Free investor sees a strategy upgrade prompt and no research content',
    (tester) async {
      await tester.binding.setSurfaceSize(const Size(1280, 900));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final session = FakeAuthService.authenticatedSession();
      final auth = FakeAuthService(
        initialSession: session.copyWith(
          user: {
            ...session.user!,
            'organizations': [
              {
                'organization_slug': 'alpha',
                'signup_plan_tier': 'FREE',
                'is_default': true,
              },
            ],
          },
        ),
      );
      addTearDown(auth.dispose);
      await tester.pumpWidget(
        MaterialApp(
          home: UserHomeScreen(
            environmentLabel: 'development',
            authService: auth,
          ),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('Strategies').first);
      await tester.pumpAndSettle();
      expect(
        find.text('Upgrade your subscription to unlock Strategies and Signals'),
        findsOneWidget,
      );
      expect(find.text('Open Signals'), findsNothing);
      await tester.tap(find.text('View subscription plans'));
      await tester.pumpAndSettle();
      expect(find.byType(SubscriptionScreen), findsOneWidget);
    },
  );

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
              Theme.of(tester.element(find.text('Subscription plans')))
                  .brightness,
              isDark ? Brightness.dark : Brightness.light,
            );
            expect(find.text('Coming Soon'), findsNothing);
            final surfaces = ['Silver', 'Gold', 'Platinum'].map((tier) {
              final card = find.descendant(
                of: find.byKey(ValueKey('subscription-$tier')),
                matching: find.byType(AppCard),
              );
              return tester.widget<AppCard>(card).backgroundColor;
            }).toSet();
            expect(surfaces, hasLength(3));
            expect(surfaces, isNot(contains(null)));
            final silver = tester.getTopLeft(
              find.byKey(const ValueKey('subscription-Silver')),
            );
            final gold = tester.getTopLeft(
              find.byKey(const ValueKey('subscription-Gold')),
            );
            if (width < 900) {
              expect(gold.dy, greaterThan(silver.dy));
            } else {
              expect(gold.dy, silver.dy);
              expect(gold.dx, greaterThan(silver.dx));
            }
            expect(tester.takeException(), isNull);
          },
        );
      }
    }
  });
}
