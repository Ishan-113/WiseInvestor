import 'package:material_ui/material_ui.dart';

import '../../../shared/themes/app_theme_foundation.dart';
import '../../../shared/themes/app_colors.dart';

/// Theme facade for the WiseInvestor User App.
abstract final class UserTheme {
  static ThemeData get light => AppThemeFoundation.light;

  static ThemeData get dark => AppThemeFoundation.dark;

  static ThemeData forTenant(String? brandColor, Brightness brightness) =>
      AppThemeFoundation.buildTheme(
        brightness: brightness,
        tenantBrand: AppColors.parseBrand(brandColor),
      );
}
