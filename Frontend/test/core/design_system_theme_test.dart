import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/admin/app/admin_theme.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/shared/themes/app_colors.dart';
import 'package:wise_investor/shared/themes/app_semantic_colors.dart';
import 'package:wise_investor/shared/themes/app_typography.dart';

void main() {
  group('Shared Theme Assembly', () {
    test('both apps expose light and dark themes with shared brand primary', () {
      expect(UserTheme.light.brightness, Brightness.light);
      expect(UserTheme.dark.brightness, Brightness.dark);
      expect(AdminTheme.light.brightness, Brightness.light);
      expect(AdminTheme.dark.brightness, Brightness.dark);

      expect(
        UserTheme.light.colorScheme.primary,
        equals(AppColors.professionalBlue),
      );
      expect(
        AdminTheme.light.colorScheme.primary,
        equals(UserTheme.light.colorScheme.primary),
      );
      expect(
        AdminTheme.dark.colorScheme.primary,
        equals(UserTheme.dark.colorScheme.primary),
      );
      expect(
        UserTheme.light.colorScheme.secondary,
        equals(AppColors.deepNavy),
      );
    });

    test('both light and dark themes register AppSemanticColors', () {
      for (final theme in <ThemeData>[
        UserTheme.light,
        UserTheme.dark,
        AdminTheme.light,
        AdminTheme.dark,
      ]) {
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

    test('light and dark palettes use the approved background colors', () {
      expect(
        UserTheme.light.scaffoldBackgroundColor,
        equals(AppColors.light.background),
      );
      expect(
        AdminTheme.light.scaffoldBackgroundColor,
        equals(const Color(0xFFF4F6FA)),
      );
      expect(
        UserTheme.dark.scaffoldBackgroundColor,
        equals(AppColors.dark.background),
      );
      expect(
        AdminTheme.dark.scaffoldBackgroundColor,
        equals(const Color(0xFF101828)),
      );
    });

    test('Inter font family is configured across TextTheme styles', () {
      for (final theme in <ThemeData>[
        UserTheme.light,
        UserTheme.dark,
        AdminTheme.light,
        AdminTheme.dark,
      ]) {
        expect(theme.textTheme.displayLarge?.fontFamily, AppTypography.fontFamily);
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
