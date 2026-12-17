import 'package:material_ui/material_ui.dart';

/// Reusable, testable utility that computes a golden-ratio derived HSV color palette
/// from a given primary brand color.
@immutable
class HsvColorPalette {
  const HsvColorPalette({
    required this.main,
    required this.accent,
    required this.lightShade,
    required this.darkShade,
  });

  /// Generates a golden-ratio HSV palette from a [primary] base color:
  /// - [main]: retains original brand color.
  /// - [accent]: hue = (main hue - 137.5° + 360°) modulo 360°, original saturation, brightness = 95%.
  /// - [lightShade]: main hue, saturation = main saturation * 0.382, brightness = 81%.
  /// - [darkShade]: main hue, original saturation, brightness = main brightness * 0.382.
  factory HsvColorPalette.fromPrimary(Color primary) {
    final hsv = HSVColor.fromColor(primary);

    final accentHue = (hsv.hue - 137.5 + 360.0) % 360.0;
    final accent = HSVColor.fromAHSV(
      hsv.alpha,
      accentHue,
      hsv.saturation,
      0.95,
    ).toColor();

    final lightShade = HSVColor.fromAHSV(
      hsv.alpha,
      hsv.hue,
      hsv.saturation * 0.382,
      0.81,
    ).toColor();

    final darkShade = HSVColor.fromAHSV(
      hsv.alpha,
      hsv.hue,
      hsv.saturation,
      hsv.value * 0.382,
    ).toColor();

    return HsvColorPalette(
      main: primary,
      accent: accent,
      lightShade: lightShade,
      darkShade: darkShade,
    );
  }

  final Color main;
  final Color accent;
  final Color lightShade;
  final Color darkShade;

  @override
  bool operator ==(Object other) {
    if (identical(this, other)) return true;
    return other is HsvColorPalette &&
        other.main == main &&
        other.accent == accent &&
        other.lightShade == lightShade &&
        other.darkShade == darkShade;
  }

  @override
  int get hashCode => Object.hash(main, accent, lightShade, darkShade);
}
