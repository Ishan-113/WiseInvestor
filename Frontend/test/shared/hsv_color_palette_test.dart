import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/shared/themes/app_colors.dart';
import 'package:wise_investor/shared/themes/hsv_color_palette.dart';

void main() {
  group('HsvColorPalette Formula & Golden Ratio Derivations', () {
    test('generates expected golden-ratio palette for primary Deep Navy', () {
      final palette = HsvColorPalette.fromPrimary(AppColors.deepNavy);

      expect(palette.main, equals(AppColors.deepNavy));

      final mainHsv = HSVColor.fromColor(AppColors.deepNavy);
      final accentHsv = HSVColor.fromColor(palette.accent);
      final lightHsv = HSVColor.fromColor(palette.lightShade);
      final darkHsv = HSVColor.fromColor(palette.darkShade);

      // Accent formula verification allows 2° for 8-bit RGB quantization.
      final expectedAccentHue = (mainHsv.hue - 137.5 + 360.0) % 360.0;
      expect(accentHsv.hue, closeTo(expectedAccentHue, 2.0));
      expect(accentHsv.saturation, closeTo(mainHsv.saturation, 0.02));
      expect(accentHsv.value, closeTo(0.95, 0.02));

      // Light shade formula verification (hue reconstruction tolerance up to 2.0° due to low-delta 8-bit RGB quantization)
      expect(lightHsv.hue, closeTo(mainHsv.hue, 2.0));
      expect(lightHsv.saturation, closeTo(mainHsv.saturation * 0.382, 0.05));
      expect(lightHsv.value, closeTo(0.81, 0.02));

      // Dark shade formula verification
      expect(darkHsv.hue, closeTo(mainHsv.hue, 2.0));
      expect(darkHsv.saturation, closeTo(mainHsv.saturation, 0.02));
      expect(darkHsv.value, closeTo(mainHsv.value * 0.382, 0.02));
    });

    test('generates expected golden-ratio palette for Professional Blue', () {
      final palette = HsvColorPalette.fromPrimary(AppColors.professionalBlue);

      expect(palette.main, equals(AppColors.professionalBlue));

      final mainHsv = HSVColor.fromColor(AppColors.professionalBlue);
      final accentHsv = HSVColor.fromColor(palette.accent);
      final lightHsv = HSVColor.fromColor(palette.lightShade);
      final darkHsv = HSVColor.fromColor(palette.darkShade);

      final expectedAccentHue = (mainHsv.hue - 137.5 + 360.0) % 360.0;
      expect(accentHsv.hue, closeTo(expectedAccentHue, 0.5));
      expect(accentHsv.value, closeTo(0.95, 0.02));
      expect(lightHsv.saturation, closeTo(mainHsv.saturation * 0.382, 0.02));
      expect(lightHsv.value, closeTo(0.81, 0.02));
      expect(darkHsv.value, closeTo(mainHsv.value * 0.382, 0.02));
    });

    test(
      'correctly handles hue wraparound for angles less than 137.5 degrees',
      () {
        // Pure Red hue = 0°
        const red = Color(0xFFFF0000);
        final paletteRed = HsvColorPalette.fromPrimary(red);
        final accentRedHsv = HSVColor.fromColor(paletteRed.accent);

        expect(
          accentRedHsv.hue,
          closeTo((0.0 - 137.5 + 360.0) % 360.0, 0.5),
        );
        expect(accentRedHsv.hue, closeTo(222.5, 0.5));

        // Orange hue = 30°
        const orange = Color(0xFFFF8000);
        final paletteOrange = HsvColorPalette.fromPrimary(orange);
        final accentOrangeHsv = HSVColor.fromColor(paletteOrange.accent);
        expect(
          accentOrangeHsv.hue,
          closeTo((30.0 - 137.5 + 360.0) % 360.0, 0.5),
        );
        expect(accentOrangeHsv.hue, closeTo(252.5, 0.5));

        // Exact angle = 137.5°
        final exactHsv = HSVColor.fromAHSV(1.0, 137.5, 0.8, 0.8);
        final paletteExact = HsvColorPalette.fromPrimary(exactHsv.toColor());
        final accentExactHsv = HSVColor.fromColor(paletteExact.accent);
        expect(accentExactHsv.hue, closeTo(0.0, 0.5));

        // High angle = 350°
        final highHsv = HSVColor.fromAHSV(1.0, 350.0, 0.8, 0.8);
        final paletteHigh = HsvColorPalette.fromPrimary(highHsv.toColor());
        final accentHighHsv = HSVColor.fromColor(paletteHigh.accent);
        expect(accentHighHsv.hue, closeTo(212.5, 0.5));
      },
    );

    test('correctly handles boundary values (black, white, grey)', () {
      const black = Color(0xFF000000);
      final paletteBlack = HsvColorPalette.fromPrimary(black);
      final darkBlackHsv = HSVColor.fromColor(paletteBlack.darkShade);
      expect(darkBlackHsv.value, equals(0.0));

      const white = Color(0xFFFFFFFF);
      final paletteWhite = HsvColorPalette.fromPrimary(white);
      final lightWhiteHsv = HSVColor.fromColor(paletteWhite.lightShade);
      expect(lightWhiteHsv.saturation, equals(0.0));
      expect(lightWhiteHsv.value, closeTo(0.81, 0.01));

      const grey = Color(0xFF808080);
      final paletteGrey = HsvColorPalette.fromPrimary(grey);
      final greyAccentHsv = HSVColor.fromColor(paletteGrey.accent);
      final greyLightHsv = HSVColor.fromColor(paletteGrey.lightShade);
      final greyDarkHsv = HSVColor.fromColor(paletteGrey.darkShade);
      expect(greyAccentHsv.saturation, equals(0.0));
      expect(greyAccentHsv.value, closeTo(0.95, 0.01));
      expect(greyLightHsv.saturation, equals(0.0));
      expect(greyLightHsv.value, closeTo(0.81, 0.01));
      expect(greyDarkHsv.value, closeTo(128 / 255 * 0.382, 0.01));
    });

    test('preserves alpha transparency across generated shades', () {
      const semiTransparent = Color(0x80172B4D);
      final palette = HsvColorPalette.fromPrimary(semiTransparent);

      expect(palette.main.a, closeTo(0.5, 0.01));
      expect(palette.accent.a, closeTo(0.5, 0.01));
      expect(palette.lightShade.a, closeTo(0.5, 0.01));
      expect(palette.darkShade.a, closeTo(0.5, 0.01));
    });

    test('supports value equality and hashCode', () {
      final palette1 = HsvColorPalette.fromPrimary(AppColors.deepNavy);
      final palette2 = HsvColorPalette.fromPrimary(AppColors.deepNavy);
      final palette3 = HsvColorPalette.fromPrimary(AppColors.professionalBlue);

      expect(palette1, equals(palette2));
      expect(palette1.hashCode, equals(palette2.hashCode));
      expect(palette1, isNot(equals(palette3)));
    });
  });
}
