import 'package:material_ui/material_ui.dart';

/// Centralized 4px-increment spacing scale built on an 8px base unit.
abstract final class AppSpacing {
  /// Base grid unit in logical pixels.
  static const double base = 8;

  /// 4px — micro spacing (inline icon/badge gaps).
  static const double s4 = 4;

  /// 8px — tight spacing (base unit).
  static const double s8 = 8;

  /// 12px — compact spacing (form field internal gaps, small gutters).
  static const double s12 = 12;

  /// 16px — default element spacing and card padding.
  static const double s16 = 16;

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
  static const EdgeInsets cardPadding = EdgeInsets.all(s16);
  static const EdgeInsets compactPadding = EdgeInsets.all(s12);
}

/// Moderate corner-radius scale in logical pixels.
abstract final class AppRadius {
  static const double small = 6;
  static const double medium = 8;
  static const double large = 12;
  static const double extraLarge = 16;

  static const BorderRadius smallAll = BorderRadius.all(Radius.circular(small));
  static const BorderRadius mediumAll =
      BorderRadius.all(Radius.circular(medium));
  static const BorderRadius largeAll = BorderRadius.all(Radius.circular(large));
  static const BorderRadius extraLargeAll =
      BorderRadius.all(Radius.circular(extraLarge));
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
