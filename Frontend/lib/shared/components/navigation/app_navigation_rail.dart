import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_spacing.dart';
import 'app_nav_glass.dart';
import 'app_nav_item.dart';

/// Reusable tablet navigation rail component.
class AppNavigationRailNav extends StatelessWidget {
  const AppNavigationRailNav({
    super.key,
    required this.items,
    required this.selectedId,
    required this.onItemSelected,
    this.header,
    this.footer,
    this.extended = false,
  });

  /// List of navigation destination items.
  final List<AppNavItem> items;

  /// ID of currently selected item.
  final String selectedId;

  /// Callback when an item is selected.
  final ValueChanged<String> onItemSelected;

  /// Optional header widget.
  final Widget? header;

  /// Optional footer widget.
  final Widget? footer;

  /// Whether the rail is extended.
  final bool extended;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colorScheme = theme.colorScheme;
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final selectedIndex = items.indexWhere((item) => item.id == selectedId);

    return AppNavGlass(
      border: Border(right: BorderSide(color: palette.border)),
      child: LayoutBuilder(
        builder: (context, constraints) {
          return SingleChildScrollView(
            child: ConstrainedBox(
              constraints: BoxConstraints(minHeight: constraints.maxHeight),
              child: IntrinsicHeight(
                child: NavigationRail(
                  selectedIndex: selectedIndex >= 0 ? selectedIndex : 0,
                  onDestinationSelected: (index) {
                    final item = items[index];
                    if (item.enabled) {
                      onItemSelected(item.id);
                    }
                  },
                  extended: extended,
                  labelType: extended
                      ? NavigationRailLabelType.none
                      : NavigationRailLabelType.all,
                  backgroundColor: Colors.transparent,
                  indicatorColor: palette.interactiveContainer,
                  selectedIconTheme: IconThemeData(
                    color: palette.onInteractiveContainer,
                  ),
                  unselectedIconTheme: IconThemeData(
                    color: palette.textSecondary,
                  ),
                  selectedLabelTextStyle: theme.textTheme.labelMedium?.copyWith(
                    color: colorScheme.primary,
                    fontWeight: FontWeight.w600,
                  ),
                  unselectedLabelTextStyle: theme.textTheme.labelMedium
                      ?.copyWith(color: palette.textSecondary),
                  leading: header != null
                      ? Column(
                          children: [
                            header!,
                            const SizedBox(height: AppSpacing.s8),
                          ],
                        )
                      : null,
                  trailing: footer != null
                      ? Expanded(
                          child: Align(
                            alignment: Alignment.bottomCenter,
                            child: Padding(
                              padding: const EdgeInsets.only(
                                bottom: AppSpacing.s16,
                              ),
                              child: footer!,
                            ),
                          ),
                        )
                      : null,
                  destinations: [
                    for (final item in items)
                      NavigationRailDestination(
                        icon: Icon(item.icon),
                        selectedIcon: Icon(item.activeIcon ?? item.icon),
                        label: Text(
                          item.label,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          textAlign: TextAlign.center,
                        ),
                      ),
                  ],
                ),
              ),
            ),
          );
        },
      ),
    );
  }
}
