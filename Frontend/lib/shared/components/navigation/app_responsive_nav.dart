import 'package:material_ui/material_ui.dart';

import '../responsive/app_breakpoints.dart';
import 'app_bottom_nav.dart';
import 'app_nav_item.dart';
import 'app_navigation_rail.dart';
import 'app_sidebar_nav.dart';

/// Reusable adaptive navigation shell that automatically switches between
/// bottom navigation (mobile), navigation rail (tablet), and sidebar (desktop).
class AppResponsiveNav extends StatelessWidget {
  const AppResponsiveNav({
    super.key,
    required this.items,
    required this.selectedId,
    required this.onItemSelected,
    required this.body,
    this.header,
    this.footer,
    this.floatingActionButton,
    this.appBar,
  });

  /// List of navigation items.
  final List<AppNavItem> items;

  /// Currently selected navigation ID.
  final String selectedId;

  /// Selection callback.
  final ValueChanged<String> onItemSelected;

  /// Main content body.
  final Widget body;

  /// Optional header widget.
  final Widget? header;

  /// Optional footer widget.
  final Widget? footer;

  /// Optional floating action button.
  final Widget? floatingActionButton;

  /// Optional app bar.
  final PreferredSizeWidget? appBar;

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, constraints) {
        final screenType = AppBreakpoints.getScreenType(constraints.maxWidth);

        if (screenType == AppScreenType.mobile) {
          return Scaffold(
            appBar: appBar,
            body: body,
            bottomNavigationBar: AppBottomNav(
              items: items,
              selectedId: selectedId,
              onItemSelected: onItemSelected,
            ),
            floatingActionButton: floatingActionButton,
          );
        } else if (screenType == AppScreenType.tablet) {
          return Scaffold(
            appBar: appBar,
            body: Row(
              children: [
                AppNavigationRailNav(
                  items: items,
                  selectedId: selectedId,
                  onItemSelected: onItemSelected,
                  header: header,
                  footer: footer,
                ),
                Expanded(child: body),
              ],
            ),
            floatingActionButton: floatingActionButton,
          );
        } else {
          return Scaffold(
            appBar: appBar,
            body: Row(
              children: [
                AppSidebarNav(
                  items: items,
                  selectedId: selectedId,
                  onItemSelected: onItemSelected,
                  header: header,
                  footer: footer,
                ),
                Expanded(child: body),
              ],
            ),
            floatingActionButton: floatingActionButton,
          );
        }
      },
    );
  }
}
