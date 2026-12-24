import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/account/screens/subscription_screen.dart';

void main() {
  testWidgets('all paid plan cards open the corresponding payment page', (
    tester,
  ) async {
    await tester.binding.setSurfaceSize(const Size(1280, 900));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final opened = <String>[];
    await tester.pumpWidget(
      MaterialApp(
        home: SubscriptionScreen(
          organizationName: 'RMB',
          onSelectTier: (_) async =>
              fail('Opening checkout must not activate a tier'),
          onCheckout: (tier, create) async {
            expect(create, isFalse);
            opened.add(tier);
            return {'mode': 'DISABLED'};
          },
        ),
      ),
    );
    await tester.pumpAndSettle();
    for (final plan in ['Silver', 'Gold', 'Platinum']) {
      final button = find.descendant(
        of: find.byKey(ValueKey('subscription-$plan')),
        matching: find.text('Make payment'),
      );
      expect(button, findsOneWidget);
      await tester.tap(button);
      await tester.pumpAndSettle();
      expect(find.text('Payment'), findsOneWidget);
      expect(find.text('RMB'), findsWidgets);
      expect(find.text('WiseInvestor'), findsNothing);
      expect(find.text('$plan subscription'), findsOneWidget);
      expect(
        find.textContaining('Payments are not activated yet'),
        findsOneWidget,
      );
      await tester.pageBack();
      await tester.pumpAndSettle();
    }
    expect(opened, ['SILVER', 'GOLD', 'PLATINUM']);
  });

  testWidgets(
    'disabled gateway cannot present a pay or demo activation action',
    (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          home: HostedPaymentScreen(
            tier: 'GOLD',
            amount: 1000,
            load: (_) async => {'mode': 'DISABLED'},
            onDemo: () async => fail('Demo must not run'),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(
        find.textContaining('Payments are not activated yet'),
        findsOneWidget,
      );
      expect(find.text('Create secure checkout'), findsNothing);
      expect(find.text('Complete demo payment'), findsNothing);
    },
  );

  testWidgets('hosted checkout remains pending until server verifies payment', (
    tester,
  ) async {
    var started = false;
    await tester.pumpWidget(
      MaterialApp(
        home: HostedPaymentScreen(
          tier: 'GOLD',
          amount: 1000,
          load: (create) async {
            if (create) started = true;
            return {
              'mode': 'RAZORPAY_TEST',
              if (started) 'status': 'PENDING',
              if (started) 'checkout_url': 'https://rzp.io/i/fixture',
            };
          },
          onDemo: () async => fail('Do not bypass hosted checkout'),
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Create secure checkout'));
    await tester.pumpAndSettle();
    expect(
      find.textContaining('Awaiting payment verification'),
      findsOneWidget,
    );
    expect(find.text('Continue to secure payment'), findsOneWidget);
    expect(find.text('Payment verified.'), findsNothing);
    await tester.tap(find.text('Check payment status'));
    await tester.pumpAndSettle();
    expect(
      find.textContaining('Awaiting payment verification'),
      findsOneWidget,
    );
  });
}
