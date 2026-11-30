/// Standard screen size breakpoints for WiseInvestor responsive design.
abstract final class AppBreakpoints {
  static const double mobileMax = 599.0;
  static const double tabletMin = 600.0;
  static const double tabletMax = 1023.0;
  static const double desktopMin = 1024.0;

  static AppScreenType getScreenType(double width) {
    if (width < tabletMin) {
      return AppScreenType.mobile;
    } else if (width <= tabletMax) {
      return AppScreenType.tablet;
    } else {
      return AppScreenType.desktop;
    }
  }
}

/// Screen type classifications.
enum AppScreenType {
  mobile,
  tablet,
  desktop,
}
