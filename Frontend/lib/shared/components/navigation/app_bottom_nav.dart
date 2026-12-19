import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import 'app_nav_glass.dart';
import 'app_nav_item.dart';

/// Reusable mobile bottom navigation bar component.
class AppBottomNav extends StatelessWidget {
  const AppBottomNav({
    super.key,
    required this.items,
    required this.selectedId,
    required this.onItemSelected,
  });

  /// List of navigation destination items.
  final List<AppNavItem> items;

  /// ID of currently selected item.
  final String selectedId;

  /// Callback when an item is selected.
  final ValueChanged<String> onItemSelected;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final selectedIndex = items.indexWhere((item) => item.id == selectedId);

    return AppNavGlass(
      border: Border(top: BorderSide(color: palette.border)),
      child: NavigationBar(
        selectedIndex: selectedIndex >= 0 ? selectedIndex : 0,
        onDestinationSelected: (index) {
          final item = items[index];
          if (item.enabled) {
            onItemSelected(item.id);
          }
        },
        backgroundColor: Colors.transparent,
        indicatorColor: palette.interactiveContainer,
        elevation: 0,
        labelBehavior: NavigationDestinationLabelBehavior.onlyShowSelected,
        labelTextStyle: WidgetStatePropertyAll(
          theme.textTheme.labelSmall?.copyWith(
            fontSize: 10.5,
            overflow: TextOverflow.ellipsis,
          ),
        ),
        destinations: [
          for (final item in items)
            NavigationDestination(
              icon: Icon(item.icon),
              selectedIcon: Icon(item.activeIcon ?? item.icon),
              label: item.label,
            ),
        ],
      ),
    );
  }
}
