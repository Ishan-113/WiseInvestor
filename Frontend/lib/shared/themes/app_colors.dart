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
  /// Primary institutional brand anchor: Deep Navy.
  static const Color deepNavy = Color(0xFF172B4D);

  /// Secondary institutional shade used for dark-surface accents and headers.
  static const Color deepNavyMuted = Color(0xFF223B66);

  /// Primary interactive action color: Professional Blue.
  static const Color professionalBlue = Color(0xFF2563EB);

  /// Pressed/hover variant of [professionalBlue].
  static const Color professionalBlueDark = Color(0xFF1D4ED8);

  /// Lighter blue tint for readable interactive links/highlights on dark surfaces.
  static const Color professionalBlueSoft = Color(0xFF60A5FA);

  /// Centralized golden-ratio derived HSV palette from the existing primary brand [professionalBlue].
  static final HsvColorPalette brandHsvPalette = HsvColorPalette.fromPrimary(
    professionalBlue,
  );

  /// Light mode neutral and interactive palette.
  static final AppColorPalette light = AppColorPalette(
    background: const Color(0xFFF4F6FA),
    surface: const Color(0xFFFFFFFF),
    surfaceSubtle: const Color(0xFFF8FAFC),
    surfaceMuted: const Color(0xFFEEF2F6),
    textPrimary: const Color(0xFF172B4D),
    textSecondary: const Color(0xFF667085),
    textMuted: const Color(0xFF98A2B3),
    textDisabled: const Color(0xFFCBD5E1),
    border: const Color(0xFFE2E8F0),
    borderStrong: const Color(0xFFCBD5E1),
    interactivePrimary: professionalBlue,
    interactivePrimaryHover: professionalBlueDark,
    onInteractivePrimary: const Color(0xFFFFFFFF),
    interactiveLink: professionalBlue,
    interactiveContainer: const Color(0xFFEFF6FF),
    onInteractiveContainer: const Color(0xFF1E3A8A),
    disabledBackground: const Color(0xFFE2E8F0),
    disabledForeground: const Color(0xFF94A3B8),
    scrim: const Color(0x52101828),
    accent: brandHsvPalette.accent,
    onAccent: const Color(0xFF172B4D),
    lightShade: brandHsvPalette.lightShade,
    darkShade: brandHsvPalette.darkShade,
  );

  /// Dark mode neutral and interactive palette.
  static final AppColorPalette dark = AppColorPalette(
    background: const Color(0xFF101828),
    surface: const Color(0xFF1D2939),
    surfaceSubtle: const Color(0xFF172233),
    surfaceMuted: const Color(0xFF27364B),
    textPrimary: const Color(0xFFF2F4F7),
    textSecondary: const Color(0xFF98A2B3),
    textMuted: const Color(0xFF667085),
    textDisabled: const Color(0xFF475467),
    border: const Color(0xFF344054),
    borderStrong: const Color(0xFF475467),
    interactivePrimary: professionalBlue,
    interactivePrimaryHover: const Color(0xFF3B82F6),
    onInteractivePrimary: const Color(0xFFFFFFFF),
    interactiveLink: professionalBlueSoft,
    interactiveContainer: const Color(0xFF1E3A8A),
    onInteractiveContainer: const Color(0xFFDBEAFE),
    disabledBackground: const Color(0xFF27364B),
    disabledForeground: const Color(0xFF667085),
    scrim: const Color(0x80000000),
    accent: brandHsvPalette.accent,
    onAccent: const Color(0xFF101828),
    lightShade: brandHsvPalette.lightShade,
    darkShade: brandHsvPalette.darkShade,
  );
}
