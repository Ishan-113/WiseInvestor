import 'package:material_ui/material_ui.dart';
import 'app_breakpoints.dart';

/// Reusable layout builder that adapts UI between mobile, tablet, and desktop views.
class AppResponsiveLayout extends StatelessWidget {
  const AppResponsiveLayout({
    super.key,
    required this.mobileBuilder,
    this.tabletBuilder,
    required this.desktopBuilder,
  });

  /// Builder for mobile viewports.
  final WidgetBuilder mobileBuilder;

  /// Optional builder for tablet viewports (falls back to desktop builder if null).
  final WidgetBuilder? tabletBuilder;

  /// Builder for desktop viewports.
  final WidgetBuilder desktopBuilder;

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, constraints) {
        final screenType = AppBreakpoints.getScreenType(constraints.maxWidth);
        switch (screenType) {
          case AppScreenType.mobile:
            return mobileBuilder(context);
          case AppScreenType.tablet:
            return (tabletBuilder ?? desktopBuilder)(context);
          case AppScreenType.desktop:
            return desktopBuilder(context);
        }
      },
    );
  }
}
