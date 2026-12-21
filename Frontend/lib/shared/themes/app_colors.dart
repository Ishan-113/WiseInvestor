import 'package:material_ui/material_ui.dart';

import 'hsv_color_palette.dart';

/// Immutable color palette for a single brightness mode.
@immutable
class AppColorPalette {
  const AppColorPalette({
    required this.background,
    required this.surface,
    required this.surfaceSubtle,
    required this.surfaceMuted,
    required this.textPrimary,
    required this.textSecondary,
    required this.textMuted,
    required this.textDisabled,
    required this.border,
    required this.borderStrong,
    required this.interactivePrimary,
    required this.interactivePrimaryHover,
    required this.onInteractivePrimary,
    required this.interactiveLink,
    required this.interactiveContainer,
    required this.onInteractiveContainer,
    required this.disabledBackground,
    required this.disabledForeground,
    required this.scrim,
    required this.accent,
    required this.onAccent,
    required this.lightShade,
    required this.darkShade,
  });

  final Color background;
  final Color surface;
  final Color surfaceSubtle;
  final Color surfaceMuted;
  final Color textPrimary;
  final Color textSecondary;
  final Color textMuted;
  final Color textDisabled;
  final Color border;
  final Color borderStrong;
  final Color interactivePrimary;
  final Color interactivePrimaryHover;
  final Color onInteractivePrimary;
  final Color interactiveLink;
  final Color interactiveContainer;
  final Color onInteractiveContainer;
  final Color disabledBackground;
  final Color disabledForeground;
  final Color scrim;

  /// Golden-ratio derived accent color.
  final Color accent;

  /// Foreground color for text/icons rendered on [accent].
  final Color onAccent;

  /// Golden-ratio derived light shade for subtle surfaces and highlights.
  final Color lightShade;

  /// Golden-ratio derived dark shade for headers, borders, and dark surface tones.
  final Color darkShade;
}

/// Centralized brand and neutral color tokens for WiseInvestor.
abstract final class AppColors {
  /// Primary brand anchor: deep graphite.
  static const Color deepGraphite = Color(0xFF172522);

  /// Secondary institutional shade used for dark-surface accents and headers.
  static const Color deepGraphiteMuted = Color(0xFF26443D);

  /// Primary interactive action color: harbor teal.
  static const Color brandTeal = Color(0xFF006B60);

  /// Pressed/hover variant of [brandTeal].
  static const Color brandTealDark = Color(0xFF00574D);

  /// Soft teal tint for readable interactive links/highlights on dark surfaces.
  static const Color brandTealSoft = Color(0xFF78DACE);

  /// Centralized golden-ratio derived HSV palette from the existing primary brand [brandTeal].
  static final HsvColorPalette brandHsvPalette = HsvColorPalette.fromPrimary(
    brandTeal,
  );

  /// Silver edge light over a dense, quiet reading surface.
  /// Painted once per card without backdrops, animation or noise textures.
  static LinearGradient frostedCardGradient(bool isDark) => LinearGradient(
    begin: Alignment.topLeft,
    end: Alignment.bottomRight,
    stops: const [0, 0.34, 0.76, 1],
    colors: isDark
        ? const [
            Color(0xF04A5653),
            Color(0xF0283532),
            Color(0xFA1A2724),
            Color(0xF5223530),
          ]
        : const [
            Color(0xFFFFFFFF),
            Color(0xF7FFFFFF),
            Color(0xF5F1F6F4),
            Color(0xF8E4ECE8),
          ],
  );

  /// Light mode neutral and interactive palette.
  static final AppColorPalette light = AppColorPalette(
    background: const Color(0xFFF0F4F1),
    surface: const Color(0xFFFFFFFF),
    surfaceSubtle: const Color(0xFFF8FAF8),
    surfaceMuted: const Color(0xFFE7EFEB),
    textPrimary: const Color(0xFF172522),
    textSecondary: const Color(0xFF526761),
    textMuted: const Color(0xFF688078),
    textDisabled: const Color(0xFFBACCC4),
    border: const Color(0xFFD9E5DF),
    borderStrong: const Color(0xFFBACCC4),
    interactivePrimary: brandTeal,
    interactivePrimaryHover: brandTealDark,
    onInteractivePrimary: const Color(0xFFFFFFFF),
    interactiveLink: brandTeal,
    interactiveContainer: const Color(0xFFDDF3EC),
    onInteractiveContainer: const Color(0xFF123D35),
    disabledBackground: const Color(0xFFD9E5DF),
    disabledForeground: const Color(0xFF758B82),
    scrim: const Color(0x52111918),
    accent: brandHsvPalette.accent,
    onAccent: const Color(0xFF172522),
    lightShade: brandHsvPalette.lightShade,
    darkShade: brandHsvPalette.darkShade,
  );

  /// Dark mode neutral and interactive palette.
  static final AppColorPalette dark = AppColorPalette(
    background: const Color(0xFF111918),
    surface: const Color(0xFF1B2826),
    surfaceSubtle: const Color(0xFF162220),
    surfaceMuted: const Color(0xFF283A35),
    textPrimary: const Color(0xFFF0F7F4),
    textSecondary: const Color(0xFFB7CCC4),
    textMuted: const Color(0xFF91ABA0),
    textDisabled: const Color(0xFF496257),
    border: const Color(0xFF344B43),
    borderStrong: const Color(0xFF496257),
    interactivePrimary: brandTealSoft,
    interactivePrimaryHover: const Color(0xFF9CE9DC),
    onInteractivePrimary: const Color(0xFF172522),
    interactiveLink: brandTealSoft,
    interactiveContainer: const Color(0xFF123D35),
    onInteractiveContainer: const Color(0xFFBDF1E5),
    disabledBackground: const Color(0xFF283A35),
    disabledForeground: const Color(0xFF526761),
    scrim: const Color(0x80000000),
    accent: brandHsvPalette.accent,
    onAccent: const Color(0xFF111918),
    lightShade: brandHsvPalette.lightShade,
    darkShade: brandHsvPalette.darkShade,
  );
}
