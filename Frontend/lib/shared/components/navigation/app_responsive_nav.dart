import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_spacing.dart';
import '../responsive/app_breakpoints.dart';
import 'app_bottom_nav.dart';
import 'app_nav_item.dart';
import 'app_navigation_rail.dart';
import 'app_sidebar_nav.dart';

/// Reusable adaptive navigation shell that automatically switches between
/// bottom navigation (mobile), navigation rail (tablet), and sidebar (desktop).
///
/// When more than 5 destinations are configured, mobile bottom navigation
/// automatically groups overflow items into a compact "More" menu sheet so
/// tabs never overflow or become cramped on narrow viewports.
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
    this.mobilePrimaryIds,
  });

  static const String _moreNavId = '__more__';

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

  /// Optional ordered list of item IDs to prioritize in the mobile bottom bar
  /// when [items] has more than 5 destinations (max 4 shown alongside "More").
  final List<String>? mobilePrimaryIds;

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, constraints) {
        final screenType = AppBreakpoints.getScreenType(constraints.maxWidth);

        if (screenType == AppScreenType.mobile) {
          final needsMoreMenu = items.length > 5;
          final List<AppNavItem> primaryItems;
          final List<AppNavItem> overflowItems;

          if (!needsMoreMenu) {
            primaryItems = items;
            overflowItems = const <AppNavItem>[];
          } else {
            final preferred = <AppNavItem>[];
            if (mobilePrimaryIds != null && mobilePrimaryIds!.isNotEmpty) {
              for (final id in mobilePrimaryIds!) {
                for (final item in items) {
                  if (item.id == id &&
                      !preferred.any((e) => e.id == item.id) &&
                      preferred.length < 4) {
                    preferred.add(item);
                  }
                }
              }
            }
            for (final item in items) {
              if (preferred.length >= 4) break;
              if (!preferred.any((e) => e.id == item.id)) {
                preferred.add(item);
              }
            }
            primaryItems = preferred;
            final primarySet = preferred.map((e) => e.id).toSet();
            overflowItems = items
                .where((item) => !primarySet.contains(item.id))
                .toList(growable: false);
          }

          final isOverflowSelected = overflowItems.any(
            (item) => item.id == selectedId,
          );

          final bottomItems = needsMoreMenu
              ? <AppNavItem>[
                  ...primaryItems,
                  const AppNavItem(
                    id: _moreNavId,
                    label: 'More',
                    icon: Icons.more_horiz_rounded,
                    activeIcon: Icons.apps_rounded,
                  ),
                ]
              : primaryItems;

          return Scaffold(
            appBar: appBar,
            body: body,
            bottomNavigationBar: AppBottomNav(
              items: bottomItems,
              selectedId: isOverflowSelected ? _moreNavId : selectedId,
              onItemSelected: (id) {
                if (id == _moreNavId) {
                  _showMoreSheet(context, overflowItems);
                } else {
                  onItemSelected(id);
                }
              },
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

  Future<void> _showMoreSheet(
    BuildContext context,
    List<AppNavItem> overflowItems,
  ) async {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    await showModalBottomSheet<void>(
      context: context,
      backgroundColor: palette.surface,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(16)),
      ),
      builder: (sheetContext) {
        return SafeArea(
          child: SingleChildScrollView(
            padding: const EdgeInsets.symmetric(
              horizontal: AppSpacing.s16,
              vertical: AppSpacing.s16,
            ),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Text(
                        'More Workspaces',
                        style: theme.textTheme.titleMedium?.copyWith(
                          color: palette.textPrimary,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                    ),
                    IconButton(
                      icon: const Icon(Icons.close_rounded),
                      tooltip: 'Close menu',
                      onPressed: () => Navigator.of(sheetContext).pop(),
                    ),
                  ],
                ),
                const SizedBox(height: AppSpacing.s8),
                for (final item in overflowItems)
                  Padding(
                    padding: const EdgeInsets.only(bottom: AppSpacing.s8),
                    child: Material(
                      color: item.id == selectedId
                          ? palette.interactiveContainer
                          : palette.surfaceSubtle,
                      shape: RoundedRectangleBorder(
                        borderRadius: AppRadius.mediumAll,
                        side: BorderSide(
                          color: item.id == selectedId
                              ? palette.interactivePrimary
                              : palette.border,
                        ),
                      ),
                      clipBehavior: Clip.antiAlias,
                      child: InkWell(
                        onTap: item.enabled
                            ? () {
                                Navigator.of(sheetContext).pop();
                                onItemSelected(item.id);
                              }
                            : null,
                        child: Padding(
                          padding: const EdgeInsets.symmetric(
                            horizontal: AppSpacing.s16,
                            vertical: AppSpacing.s12,
                          ),
                          child: Row(
                            children: [
                              Icon(
                                item.id == selectedId
                                    ? (item.activeIcon ?? item.icon)
                                    : item.icon,
                                color: item.id == selectedId
                                    ? palette.onInteractiveContainer
                                    : palette.textPrimary,
                              ),
                              const SizedBox(width: AppSpacing.s12),
                              Expanded(
                                child: Text(
                                  item.label,
                                  style: theme.textTheme.bodyLarge?.copyWith(
                                    color: item.id == selectedId
                                        ? palette.onInteractiveContainer
                                        : palette.textPrimary,
                                    fontWeight: item.id == selectedId
                                        ? FontWeight.w600
                                        : FontWeight.w500,
                                  ),
                                ),
                              ),
                              if (item.id == selectedId)
                                Icon(
                                  Icons.check_circle_rounded,
                                  size: 18,
                                  color: palette.interactivePrimary,
                                ),
                            ],
                          ),
                        ),
                      ),
                    ),
                  ),
              ],
            ),
          ),
        );
      },
    );
  }
}
