import 'package:material_ui/material_ui.dart';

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

  /// Light mode neutral and interactive palette.
  static const AppColorPalette light = AppColorPalette(
    background: Color(0xFFF4F6FA),
    surface: Color(0xFFFFFFFF),
    surfaceSubtle: Color(0xFFF8FAFC),
    surfaceMuted: Color(0xFFEEF2F6),
    textPrimary: Color(0xFF172B4D),
    textSecondary: Color(0xFF667085),
    textMuted: Color(0xFF98A2B3),
    textDisabled: Color(0xFFCBD5E1),
    border: Color(0xFFE2E8F0),
    borderStrong: Color(0xFFCBD5E1),
    interactivePrimary: professionalBlue,
    interactivePrimaryHover: professionalBlueDark,
    onInteractivePrimary: Color(0xFFFFFFFF),
    interactiveLink: professionalBlue,
    interactiveContainer: Color(0xFFEFF6FF),
    onInteractiveContainer: Color(0xFF1E3A8A),
    disabledBackground: Color(0xFFE2E8F0),
    disabledForeground: Color(0xFF94A3B8),
    scrim: Color(0x52101828),
  );

  /// Dark mode neutral and interactive palette.
  static const AppColorPalette dark = AppColorPalette(
    background: Color(0xFF101828),
    surface: Color(0xFF1D2939),
    surfaceSubtle: Color(0xFF172233),
    surfaceMuted: Color(0xFF27364B),
    textPrimary: Color(0xFFF2F4F7),
    textSecondary: Color(0xFF98A2B3),
    textMuted: Color(0xFF667085),
    textDisabled: Color(0xFF475467),
    border: Color(0xFF344054),
    borderStrong: Color(0xFF475467),
    interactivePrimary: professionalBlue,
    interactivePrimaryHover: Color(0xFF3B82F6),
    onInteractivePrimary: Color(0xFFFFFFFF),
    interactiveLink: professionalBlueSoft,
    interactiveContainer: Color(0xFF1E3A8A),
    onInteractiveContainer: Color(0xFFDBEAFE),
    disabledBackground: Color(0xFF27364B),
    disabledForeground: Color(0xFF667085),
    scrim: Color(0x80000000),
  );
}
