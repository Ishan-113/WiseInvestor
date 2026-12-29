import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/screens/user_landing_screen.dart';
import 'package:wise_investor/core/organizations/organization_model.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/shared/themes/app_colors.dart';
import 'package:wise_investor/shared/themes/app_semantic_colors.dart';

void main() {
  testWidgets('platform landing displays approved brand mark', (tester) async {
    await tester.binding.setSurfaceSize(const Size(1280, 900));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(const MaterialApp(home: UserLandingScreen()));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('intuvane-platform-mark')), findsWidgets);
    expect(find.text('Intuvane'), findsWidgets);
    expect(tester.takeException(), isNull);
  });

  testWidgets(
    'tenant landing renders custom text without leaking to another tenant',
    (tester) async {
      await tester.binding.setSurfaceSize(const Size(1280, 900));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final branded = OrganizationSummary.fromJson({
        'id': 1,
        'name': 'Alpha Advisory',
        'slug': 'alpha',
        'brand_color': '#3355CC',
        'welcome_message': 'Custom introductory text',
        'landing_copy': {
          'hero_eyebrow': 'ALPHA PORTAL',
          'hero_title': 'Alpha welcome headline',
          'features_title': 'Alpha features',
          'strategies_title': 'Alpha strategies',
          'strategies_text': 'Custom strategy details',
          'footer_text': 'Alpha custom footer',
        },
      });
      await tester.pumpWidget(
        MaterialApp(home: UserLandingScreen(organization: branded)),
      );
      await tester.pumpAndSettle();
      expect(find.text('Alpha welcome headline'), findsOneWidget);
      expect(find.text('Custom introductory text'), findsOneWidget);
      expect(find.text('Alpha features'), findsOneWidget);
      expect(find.text('Alpha strategies'), findsOneWidget);
      expect(find.text('Strategy signals'), findsNothing);
      expect(find.text('Custom strategy details'), findsOneWidget);
      expect(find.text('Alpha custom footer'), findsOneWidget);
      expect(find.text('Intuvane'), findsNothing);
      expect(find.byIcon(Icons.insights_rounded), findsNothing);
      expect(
        find.byKey(const ValueKey('intuvane-platform-mark')),
        findsNothing,
      );
      expect(find.text('Customer reviews'), findsOneWidget);
      expect(find.text('Read published customer feedback.'), findsOneWidget);
      final alphaButton = tester
          .widget<FilledButton>(
            find.widgetWithText(FilledButton, 'Create account'),
          )
          .style!
          .backgroundColor!
          .resolve(<WidgetState>{});

      await tester.pumpWidget(
        const MaterialApp(
          home: UserLandingScreen(
            organization: OrganizationSummary(id: 2, name: 'RMB', slug: 'rmb'),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Alpha welcome headline'), findsNothing);
      expect(find.text('Alpha strategies'), findsNothing);
      expect(find.text('Custom strategy details'), findsNothing);
      expect(find.text('RMB'), findsWidgets);
      expect(find.text('Inside your workspace'), findsOneWidget);
      expect(find.text('Strategy signals'), findsOneWidget);
      expect(find.byIcon(Icons.insights_rounded), findsNothing);
      expect(
        find.byKey(const ValueKey('intuvane-platform-mark')),
        findsNothing,
      );
      final betaButton = tester
          .widget<FilledButton>(
            find.widgetWithText(FilledButton, 'Create account'),
          )
          .style!
          .backgroundColor!
          .resolve(<WidgetState>{});
      expect(alphaButton, isNot(betaButton));
      expect(tester.takeException(), isNull);
    },
  );

  for (final width in [360.0, 1280.0]) {
    testWidgets('legal footer routes stay in the tenant at width $width', (
      tester,
    ) async {
      await tester.binding.setSurfaceSize(Size(width, 900));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      const links = {
        'Cookie & browser storage policy': 'cookie-policy',
        'Investor Charter': 'investor-charter',
      };
      for (final slug in ['alpha', 'beta']) {
        final organization = OrganizationSummary(
          id: slug == 'alpha' ? 1 : 2,
          name: '$slug Advisory',
          slug: slug,
        );
        await tester.pumpWidget(
          MaterialApp(
            key: ValueKey(slug),
            home: UserLandingScreen(organization: organization),
            routes: {
              for (final page in links.values)
                '/p/$slug/information/page/$page': (context) {
                  final arguments =
                      ModalRoute.of(context)!.settings.arguments
                          as Map<String, dynamic>;
                  expect(arguments['platform'], isFalse);
                  expect(arguments['slug'], page);
                  return Scaffold(
                    body: Text('/p/$slug/information/page/$page'),
                  );
                },
            },
          ),
        );
        await tester.pumpAndSettle();
        for (final entry in links.entries) {
          final link = find.text(entry.key);
          expect(link, findsOneWidget);
          await tester.ensureVisible(link);
          await tester.tap(link);
          await tester.pumpAndSettle();
          final destination = find.text(
            '/p/$slug/information/page/${entry.value}',
          );
          expect(destination, findsOneWidget);
          Navigator.of(tester.element(destination)).pop();
          await tester.pumpAndSettle();
        }
        expect(tester.takeException(), isNull);
      }
    });
  }

  test('tenant theme is readable and keeps financial status colors fixed', () {
    expect(AppColors.parseBrand('invalid'), AppColors.brandTeal);
    for (final brightness in Brightness.values) {
      final standard = UserTheme.forTenant(null, brightness);
      expect(
        UserTheme.forTenant('#006B60', brightness).colorScheme.primary,
        standard.colorScheme.primary,
      );
      for (final color in ['#3355CC', '#FFFFFF', '#000000', '#F80000']) {
        final branded = UserTheme.forTenant(color, brightness);
        expect(
          AppColors.contrast(
            branded.colorScheme.onPrimary,
            branded.colorScheme.primary,
          ),
          greaterThanOrEqualTo(4.5),
        );
        final palette = branded.extension<AppPaletteScope>()!.palette;
        expect(
          AppColors.contrast(palette.interactiveLink, palette.surfaceMuted),
          greaterThanOrEqualTo(4.5),
        );
        final semantic = branded.extension<AppSemanticColors>()!;
        final original = standard.extension<AppSemanticColors>()!;
        expect(semantic.positive, original.positive);
        expect(semantic.negative, original.negative);
        expect(semantic.warning, original.warning);
      }
      expect(
        UserTheme.forTenant('#3355CC', brightness).colorScheme.primary,
        isNot(standard.colorScheme.primary),
      );
    }
  });
}
