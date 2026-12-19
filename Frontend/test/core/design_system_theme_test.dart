import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/shared/themes/app_colors.dart';
import 'package:wise_investor/shared/themes/app_semantic_colors.dart';
import 'package:wise_investor/shared/themes/app_typography.dart';

void main() {
  group('Shared Theme Assembly', () {
    test(
      'user app exposes light and dark themes with shared brand primary',
      () {
        expect(UserTheme.light.brightness, Brightness.light);
        expect(UserTheme.dark.brightness, Brightness.dark);

        expect(
          UserTheme.light.colorScheme.primary,
          equals(AppColors.brandTeal),
        );
        expect(
          UserTheme.dark.colorScheme.primary,
          equals(AppColors.brandTealSoft),
        );
        expect(
          UserTheme.light.colorScheme.secondary,
          equals(AppColors.deepGraphite),
        );
      },
    );

    test('graphite and teal retain readable opaque content in both modes', () {
      double contrast(Color a, Color b) {
        final y = [a.computeLuminance(), b.computeLuminance()]..sort();
        return (y.last + 0.05) / (y.first + 0.05);
      }

      expect(UserTheme.light.colorScheme.primary, const Color(0xFF006B60));
      expect(UserTheme.dark.scaffoldBackgroundColor, const Color(0xFF111918));
      for (final theme in [UserTheme.light, UserTheme.dark]) {
        final colors = theme.colorScheme;
        expect(
          contrast(colors.primary, colors.onPrimary),
          greaterThanOrEqualTo(4.5),
        );
        expect(
          contrast(colors.tertiaryContainer, colors.onTertiaryContainer),
          greaterThanOrEqualTo(4.5),
        );
        expect(theme.cardTheme.color?.a, 1);
        expect(theme.inputDecorationTheme.fillColor?.a, 1);
      }
    });

    test('both light and dark themes register AppSemanticColors', () {
      for (final theme in <ThemeData>[UserTheme.light, UserTheme.dark]) {
        final semantic = theme.extension<AppSemanticColors>();
        expect(semantic, isNotNull);
      }

      expect(
        UserTheme.light.extension<AppSemanticColors>()?.positive,
        AppSemanticColors.light.positive,
      );
      expect(
        UserTheme.dark.extension<AppSemanticColors>()?.negative,
        AppSemanticColors.dark.negative,
      );
    });

    test('light and dark palettes use the approved background and golden-ratio HSV colors', () {
      expect(
        UserTheme.light.scaffoldBackgroundColor,
        equals(AppColors.light.background),
      );
      expect(
        UserTheme.dark.scaffoldBackgroundColor,
        equals(AppColors.dark.background),
      );

      expect(AppColors.light.accent, equals(AppColors.brandHsvPalette.accent));
      expect(
        AppColors.light.lightShade,
        equals(AppColors.brandHsvPalette.lightShade),
      );
      expect(
        AppColors.light.darkShade,
        equals(AppColors.brandHsvPalette.darkShade),
      );
      expect(AppColors.dark.accent, equals(AppColors.brandHsvPalette.accent));
      expect(
        AppColors.dark.lightShade,
        equals(AppColors.brandHsvPalette.lightShade),
      );
      expect(
        AppColors.dark.darkShade,
        equals(AppColors.brandHsvPalette.darkShade),
      );

      expect(
        UserTheme.light.colorScheme.tertiary,
        equals(AppColors.light.accent),
      );
      expect(
        UserTheme.light.colorScheme.tertiaryContainer,
        equals(AppColors.light.lightShade),
      );
      expect(
        UserTheme.dark.colorScheme.tertiary,
        equals(AppColors.dark.accent),
      );
      expect(
        UserTheme.dark.colorScheme.tertiaryContainer,
        equals(AppColors.dark.lightShade),
      );
    });

    test('Inter font family is configured across TextTheme styles', () {
      for (final theme in <ThemeData>[UserTheme.light, UserTheme.dark]) {
        expect(
          theme.textTheme.displayLarge?.fontFamily,
          AppTypography.fontFamily,
        );
        expect(theme.textTheme.headlineMedium?.fontFamily, 'Inter');
        expect(theme.textTheme.titleMedium?.fontFamily, 'Inter');
        expect(theme.textTheme.bodyMedium?.fontFamily, 'Inter');
        expect(theme.textTheme.labelMedium?.fontFamily, 'Inter');
      }

      final numStyle = AppTypography.financialNumber();
      expect(numStyle.fontFamily, 'Inter');
      expect(
        numStyle.fontFeatures,
        contains(const FontFeature.tabularFigures()),
      );
    });
  });
}
