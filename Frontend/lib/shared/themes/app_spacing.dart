import 'package:material_ui/material_ui.dart';

/// Centralized 4px-increment spacing scale built on an 8px base unit.
abstract final class AppSpacing {
  /// Base grid unit in logical pixels.
  static const double base = 8;

  /// 2px — optical correction for stacked label/value text.
  static const double s2 = 2;

  /// 4px — micro spacing (inline icon/badge gaps).
  static const double s4 = 4;

  /// 8px — tight spacing (base unit).
  static const double s8 = 8;

  /// 12px — compact spacing (form field internal gaps, small gutters).
  static const double s12 = 12;

  /// 16px — default element spacing and compact card padding.
  static const double s16 = 16;

  /// 20px — dense desktop gutter and hero padding.
  static const double s20 = 20;

  /// 24px — standard page padding and section spacing.
  static const double s24 = 24;

  /// 32px — large layout separation.
  static const double s32 = 32;

  /// 40px — extra-large vertical rhythm.
  static const double s40 = 40;

  /// 48px — major layout block separation.
  static const double s48 = 48;

  /// 64px — maximum structural spacing.
  static const double s64 = 64;

  /// Standard EdgeInsets built from the approved spacing scale.
  static const EdgeInsets pagePadding = EdgeInsets.all(s24);

  /// Default card interior padding for data-dense financial surfaces.
  static const EdgeInsets cardPadding = EdgeInsets.all(s12);
  static const EdgeInsets compactPadding = EdgeInsets.all(s12);
}

/// Density tokens tuned for data-dense fintech screens.
///
/// These are intentionally tighter than the base [AppSpacing] scale: financial
/// surfaces prioritise scan-ability and information per viewport over generous
/// marketing-style whitespace.
abstract final class AppDensity {
  /// Vertical gap between stacked cards/sections.
  static const double sectionGap = AppSpacing.s8;

  /// Gap between a card header and its content.
  static const double headerGap = AppSpacing.s8;

  /// Gap between rows inside a card.
  static const double rowGap = AppSpacing.s8;

  /// Gap between a metric label and its value.
  static const double labelGap = AppSpacing.s4;

  /// Default desktop page gutter.
  static const double pageGutter = AppSpacing.s20;

  /// Mobile page gutter.
  static const double pageGutterMobile = AppSpacing.s16;

  /// Top/bottom page padding for workspace bodies.
  static const double pageVertical = AppSpacing.s12;

  /// Hero card interior padding.
  static const EdgeInsets heroPadding = EdgeInsets.all(AppSpacing.s16);

  /// Compact control heights.
  static const double controlHeightSmall = 36;
  static const double controlHeightMedium = 44;
  static const double controlHeightLarge = 52;
}

/// Moderate corner-radius scale in logical pixels.
abstract final class AppRadius {
  static const double small = 6;
  static const double medium = 8;
  static const double large = 12;
  static const double extraLarge = 16;

  static const BorderRadius smallAll = BorderRadius.all(Radius.circular(small));
  static const BorderRadius mediumAll = BorderRadius.all(
    Radius.circular(medium),
  );
  static const BorderRadius largeAll = BorderRadius.all(Radius.circular(large));
  static const BorderRadius extraLargeAll = BorderRadius.all(
    Radius.circular(extraLarge),
  );
}

/// Stroke widths for subtle container borders and focus rings.
abstract final class AppBorderWidth {
  static const double standard = 1;
  static const double focus = 2;
}

/// Minimal elevation tokens favoring borders and tonal contrast over shadows.
abstract final class AppElevation {
  static const double none = 0;
  static const double subtle = 1;
  static const double low = 2;
}
