import 'package:material_ui/material_ui.dart';

import '../../../shared/themes/app_theme_foundation.dart';

abstract final class AdminTheme {
  static const Color seedColor = Color(0xFF3730A3);

  static ThemeData get light => AppThemeFoundation.buildTheme(
        seedColor: seedColor,
        brightness: Brightness.light,
      );

  static ThemeData get dark => AppThemeFoundation.buildTheme(
        seedColor: seedColor,
        brightness: Brightness.dark,
      );
}
