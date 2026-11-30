import 'package:material_ui/material_ui.dart';

/// Centralized Inter typography system for WiseInvestor.
abstract final class AppTypography {
  static const String fontFamily = 'Inter';

  static const FontWeight regular = FontWeight.w400;
  static const FontWeight medium = FontWeight.w500;
  static const FontWeight semiBold = FontWeight.w600;
  static const FontWeight bold = FontWeight.w700;

  /// Builds a restrained, Material 3-compatible [TextTheme] tuned for
  /// financial interfaces and data density.
  static TextTheme buildTextTheme({
    required Color primaryTextColor,
    required Color secondaryTextColor,
  }) {
    return TextTheme(
      displayLarge: TextStyle(
        fontFamily: fontFamily,
        fontSize: 36,
        height: 44 / 36,
        fontWeight: bold,
        letterSpacing: -0.5,
        color: primaryTextColor,
      ),
      displayMedium: TextStyle(
        fontFamily: fontFamily,
        fontSize: 30,
        height: 38 / 30,
        fontWeight: semiBold,
        letterSpacing: -0.25,
        color: primaryTextColor,
      ),
      displaySmall: TextStyle(
        fontFamily: fontFamily,
        fontSize: 26,
        height: 34 / 26,
        fontWeight: semiBold,
        letterSpacing: -0.2,
        color: primaryTextColor,
      ),
      headlineLarge: TextStyle(
        fontFamily: fontFamily,
        fontSize: 24,
        height: 32 / 24,
        fontWeight: semiBold,
        letterSpacing: -0.2,
        color: primaryTextColor,
      ),
      headlineMedium: TextStyle(
        fontFamily: fontFamily,
        fontSize: 20,
        height: 28 / 20,
        fontWeight: semiBold,
        letterSpacing: -0.15,
        color: primaryTextColor,
      ),
      headlineSmall: TextStyle(
        fontFamily: fontFamily,
        fontSize: 18,
        height: 26 / 18,
        fontWeight: semiBold,
        letterSpacing: -0.1,
        color: primaryTextColor,
      ),
      titleLarge: TextStyle(
        fontFamily: fontFamily,
        fontSize: 18,
        height: 24 / 18,
        fontWeight: semiBold,
        letterSpacing: 0,
        color: primaryTextColor,
      ),
      titleMedium: TextStyle(
        fontFamily: fontFamily,
        fontSize: 16,
        height: 24 / 16,
        fontWeight: medium,
        letterSpacing: 0.1,
        color: primaryTextColor,
      ),
      titleSmall: TextStyle(
        fontFamily: fontFamily,
        fontSize: 14,
        height: 20 / 14,
        fontWeight: medium,
        letterSpacing: 0.1,
        color: primaryTextColor,
      ),
      bodyLarge: TextStyle(
        fontFamily: fontFamily,
        fontSize: 16,
        height: 24 / 16,
        fontWeight: regular,
        letterSpacing: 0.1,
        color: primaryTextColor,
      ),
      bodyMedium: TextStyle(
        fontFamily: fontFamily,
        fontSize: 14,
        height: 20 / 14,
        fontWeight: regular,
        letterSpacing: 0.15,
        color: primaryTextColor,
      ),
      bodySmall: TextStyle(
        fontFamily: fontFamily,
        fontSize: 12,
        height: 16 / 12,
        fontWeight: regular,
        letterSpacing: 0.2,
        color: secondaryTextColor,
      ),
      labelLarge: TextStyle(
        fontFamily: fontFamily,
        fontSize: 14,
        height: 20 / 14,
        fontWeight: semiBold,
        letterSpacing: 0.1,
        color: primaryTextColor,
      ),
      labelMedium: TextStyle(
        fontFamily: fontFamily,
        fontSize: 12,
        height: 16 / 12,
        fontWeight: medium,
        letterSpacing: 0.2,
        color: secondaryTextColor,
      ),
      labelSmall: TextStyle(
        fontFamily: fontFamily,
        fontSize: 11,
        height: 16 / 11,
        fontWeight: medium,
        letterSpacing: 0.25,
        color: secondaryTextColor,
      ),
    );
  }

  /// Returns an Inter [TextStyle] configured with tabular numerals (`tnum`)
  /// so aligned currency values, prices, and percentages do not jitter.
  static TextStyle financialNumber({
    double fontSize = 16,
    double? height,
    FontWeight fontWeight = semiBold,
    Color? color,
    double letterSpacing = -0.1,
  }) {
    return TextStyle(
      fontFamily: fontFamily,
      fontSize: fontSize,
      height: height,
      fontWeight: fontWeight,
      letterSpacing: letterSpacing,
      color: color,
      fontFeatures: const <FontFeature>[FontFeature.tabularFigures()],
    );
  }

  /// Applies tabular numeral alignment to an existing [TextStyle].
  static TextStyle withTabularFigures(TextStyle style) {
    return style.copyWith(
      fontFamily: style.fontFamily ?? fontFamily,
      fontFeatures: const <FontFeature>[FontFeature.tabularFigures()],
    );
  }
}
