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

/// Theme-local palette; never mutate the global default or another tenant.
class AppPaletteScope extends ThemeExtension<AppPaletteScope> {
  const AppPaletteScope(this.palette);
  final AppColorPalette palette;

  @override
  AppPaletteScope copyWith({AppColorPalette? palette}) =>
      AppPaletteScope(palette ?? this.palette);

  @override
  AppPaletteScope lerp(covariant AppPaletteScope? other, double t) =>
      other == null || t < .5 ? this : other;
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

  static AppColorPalette of(BuildContext context) =>
      Theme.of(context).extension<AppPaletteScope>()?.palette ??
      (Theme.of(context).brightness == Brightness.dark ? dark : light);

  static Color parseBrand(String? hex) {
    if (hex == null || !RegExp(r'^#[0-9a-fA-F]{6}$').hasMatch(hex))
      return brandTeal;
    return Color(0xFF000000 | int.parse(hex.substring(1), radix: 16));
  }

  static double contrast(Color a, Color b) {
    final x = a.computeLuminance(), y = b.computeLuminance();
    return x >= y ? (x + .05) / (y + .05) : (y + .05) / (x + .05);
  }

  /// Interpolate toward a neutral extreme only as far as contrast requires.
  static Color readableOn(Color source, Color background) {
    if (contrast(source, background) >= 4.5) return source;
    const white = Color(0xFFFFFFFF), black = Color(0xFF000000);
    final target = contrast(white, background) >= contrast(black, background)
        ? white
        : black;
    for (var i = 1; i <= 20; i++) {
      final candidate = Color.lerp(source, target, i / 20)!;
      if (contrast(candidate, background) >= 4.5) return candidate;
    }
    return target;
  }

  /// Finite, contrast-aware neutral & interactive colors from the tenant seed.
  /// Financial/status colors stay in AppSemanticColors and never use this seed.
  static AppColorPalette tenantPalette(Color? seed, Brightness brightness) {
    final isDark = brightness == Brightness.dark;
    final base = isDark ? dark : light;
    if (seed == null || seed == brandTeal) return base;
    final neutral = isDark ? const Color(0xFF121719) : const Color(0xFFF5F6F8);
    final bg = Color.lerp(neutral, seed, isDark ? .035 : .018)!;
    final surface = Color.lerp(
      isDark ? const Color(0xFF202426) : Colors.white,
      seed,
      isDark ? .08 : .012,
    )!;
    final subtle = Color.lerp(
      isDark ? const Color(0xFF1A1F21) : const Color(0xFFFAFAFA),
      seed,
      .045,
    )!;
    final muted = Color.lerp(
      isDark ? const Color(0xFF2A2F32) : const Color(0xFFF1F2F4),
      seed,
      .08,
    )!;
    final primary = readableOn(seed, muted);
    final onPrimary = readableOn(
      isDark ? const Color(0xFF111111) : Colors.white,
      primary,
    );
    final container = Color.lerp(bg, primary, isDark ? .22 : .12)!;
    final onContainer = readableOn(primary, container);
    return AppColorPalette(
      background: bg,
      surface: surface,
      surfaceSubtle: subtle,
      surfaceMuted: muted,
      textPrimary: base.textPrimary,
      textSecondary: base.textSecondary,
      textMuted: base.textMuted,
      textDisabled: base.textDisabled,
      border: Color.lerp(base.border, seed, .12)!,
      borderStrong: Color.lerp(base.borderStrong, seed, .16)!,
      interactivePrimary: primary,
      interactivePrimaryHover: primary,
      onInteractivePrimary: onPrimary,
      interactiveLink: primary,
      interactiveContainer: container,
      onInteractiveContainer: onContainer,
      disabledBackground: base.disabledBackground,
      disabledForeground: base.disabledForeground,
      scrim: base.scrim,
      accent: primary,
      onAccent: onPrimary,
      lightShade: Color.lerp(primary, Colors.white, .72)!,
      darkShade: Color.lerp(primary, const Color(0xFF111111), .72)!,
    );
  }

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
