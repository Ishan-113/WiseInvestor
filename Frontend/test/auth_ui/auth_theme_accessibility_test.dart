import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/shared/authentication/authentication.dart';
import 'package:wise_investor/shared/components/components.dart';
import 'package:wise_investor/shared/themes/app_theme_foundation.dart';

import '../support/auth_ui_test_helpers.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  Future<void> setSurface(WidgetTester tester, Size size) async {
    tester.view.physicalSize = size;
    tester.view.devicePixelRatio = 1;
    await tester.pump();
  }

  testWidgets('auth scaffold selects mobile, tablet and desktop layouts', (
    WidgetTester tester,
  ) async {
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    Widget buildScaffold() => const MaterialApp(
      home: Scaffold(
        body: AuthScreenScaffold(
          appBarTitle: 'WiseInvestor',
          eyebrow: 'Secure access',
          headline: 'Responsive authentication',
          description: 'Layout follows the shared breakpoints.',
          child: SizedBox(height: 80),
        ),
      ),
    );

    await tester.pumpWidget(buildScaffold());

    await setSurface(tester, const Size(400, 800));
    await tester.pumpWidget(buildScaffold());
    final mobileCard = tester.getSize(find.byType(AppCard));
    expect(mobileCard.width, lessThanOrEqualTo(520));

    await setSurface(tester, const Size(820, 800));
    await tester.pumpWidget(buildScaffold());
    final tabletCard = tester.getSize(find.byType(AppCard));
    expect(tabletCard.width, greaterThan(mobileCard.width));
    expect(tabletCard.width, lessThanOrEqualTo(640));

    await setSurface(tester, const Size(1280, 800));
    await tester.pumpWidget(buildScaffold());
    final desktopCard = tester.getSize(find.byType(AppCard));
    expect(desktopCard.width, greaterThan(tabletCard.width));
    expect(desktopCard.width, lessThanOrEqualTo(720));
  });

  testWidgets(
    'auth screens inherit dark theme and expose accessible labels and targets',
    (WidgetTester tester) async {
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await setSurface(tester, const Size(500, 1200));
      await tester.pumpWidget(
        MaterialApp(
          theme: AppThemeFoundation.dark,
          home: Scaffold(
            body: AuthScreenScaffold(
              appBarTitle: 'WiseInvestor',
              eyebrow: 'Secure access',
              headline: 'Accessible sign in',
              description:
                  'Theme and semantics come from the shared design system.',
              child: AuthLoginForm(onSubmit: (_, _) async {}),
            ),
          ),
        ),
      );
      await pumpAuthFrame(tester);

      final context = tester.element(find.text('Accessible sign in'));
      expect(Theme.of(context).brightness, Brightness.dark);
      expect(authSemantics('Email Address'), findsOneWidget);
      expect(authSemantics('Password'), findsOneWidget);
      expect(authSemantics('Sign in'), findsOneWidget);
      expect(find.byTooltip('Show password'), findsOneWidget);

      final buttonSize = tester.getSize(find.byType(AppButton).first);
      expect(buttonSize.width, greaterThanOrEqualTo(48));
      expect(buttonSize.height, greaterThanOrEqualTo(44));
    },
  );

  testWidgets('OTP and recovery fields expose six-digit semantics', (
    WidgetTester tester,
  ) async {
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: AuthOtpForm(
              email: 'user@example.com',
              onVerify: _noopVerify,
              onResend: _noopResend,
            ),
          ),
        ),
      ),
    );
    await pumpAuthFrame(tester);

    expect(authSemantics('Six digit verification code'), findsOneWidget);
    expect(authSemantics('Email Address'), findsNothing);
    expect(authSemantics('Six digit password reset code'), findsNothing);

    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: AuthPasswordRecoveryForm(
              onRequest: _noopRequest,
              onResend: _noopResend,
              onConfirm: _noopConfirm,
              onCompleted: _noop,
            ),
          ),
        ),
      ),
    );
    await pumpAuthFrame(tester);
    expect(authSemantics('Email Address'), findsOneWidget);
    await tester.enterText(fieldAt(0), 'user@example.com');
    await tapAuth(tester, find.text('Send reset code'));

    expect(authSemantics('Six digit password reset code'), findsOneWidget);
  });
}

Finder authSemantics(String label) {
  return find.byWidgetPredicate(
    (Widget widget) => widget is Semantics && widget.properties.label == label,
  );
}

Future<void> _noopVerify(String email, String otp) async {}

Future<void> _noopResend(String email) async {}

Future<void> _noopRequest(String email) async {}

Future<void> _noopConfirm(String email, String otp, String password) async {}

void _noop() {}
