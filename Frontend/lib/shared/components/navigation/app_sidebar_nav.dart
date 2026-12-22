import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_spacing.dart';
import '../../themes/app_typography.dart';
import 'app_nav_glass.dart';
import 'app_nav_item.dart';

/// Reusable desktop sidebar navigation component styled as a professional
/// trading terminal sidebar.
class AppSidebarNav extends StatelessWidget {
  const AppSidebarNav({
    super.key,
    required this.items,
    required this.selectedId,
    required this.onItemSelected,
    this.header,
    this.footer,
    this.width = 260.0,
    this.compact = false,
  });

  /// List of navigation destination items.
  final List<AppNavItem> items;

  /// ID of currently selected item.
  final String selectedId;

  /// Callback when a navigation item is selected.
  final ValueChanged<String> onItemSelected;

  /// Optional header widget (e.g. app logo or workspace switcher).
  final Widget? header;

  /// Optional footer widget (e.g. user profile or logout).
  final Widget? footer;

  /// Sidebar width. Defaults to 260.0.
  final double width;

  /// Whether to render as an icon-only navigation rail.
  final bool compact;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colorScheme = theme.colorScheme;
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    return SizedBox(
      width: width,
      child: AppNavGlass(
        border: Border(right: BorderSide(color: palette.border)),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (header != null) ...[
              header!,
              Divider(color: palette.border, height: 1),
            ],
            Expanded(
              child: ListView.builder(
                padding: const EdgeInsets.symmetric(
                  horizontal: AppSpacing.s12,
                  vertical: AppSpacing.s16,
                ),
                itemCount: items.length,
                itemBuilder: (context, index) {
                  final item = items[index];
                  final isSelected = item.id == selectedId;
                  final isInteractive = item.enabled;

                  final backgroundColor = isSelected
                      ? palette.interactiveContainer
                      : Colors.transparent;

                  final foregroundColor = isSelected
                      ? palette.onInteractiveContainer
                      : (isInteractive
                            ? palette.textPrimary
                            : palette.textDisabled);

                  final borderColor = isSelected
                      ? palette.interactivePrimary
                      : Colors.transparent;

                  if (compact) {
                    return Padding(
                      padding: const EdgeInsets.only(bottom: AppSpacing.s8),
                      child: Tooltip(
                        message: item.label,
                        child: Material(
                          color: backgroundColor,
                          shape: RoundedRectangleBorder(
                            borderRadius: AppRadius.mediumAll,
                            side: BorderSide(
                              color: borderColor,
                              width: isSelected ? AppBorderWidth.standard : 0,
                            ),
                          ),
                          clipBehavior: Clip.antiAlias,
                          child: InkWell(
                            onTap: isInteractive
                                ? () => onItemSelected(item.id)
                                : null,
                            borderRadius: AppRadius.mediumAll,
                            child: SizedBox(
                              width: 44,
                              height: 44,
                              child: Icon(
                                isSelected
                                    ? (item.activeIcon ?? item.icon)
                                    : item.icon,
                                size: 20,
                                color: foregroundColor,
                              ),
                            ),
                          ),
                        ),
                      ),
                    );
                  }

                  return Padding(
                    padding: const EdgeInsets.only(bottom: AppSpacing.s4),
                    child: Material(
                      color: backgroundColor,
                      shape: RoundedRectangleBorder(
                        borderRadius: AppRadius.mediumAll,
                        side: BorderSide(
                          color: borderColor,
                          width: isSelected ? AppBorderWidth.standard : 0,
                        ),
                      ),
                      child: InkWell(
                        onTap: isInteractive
                            ? () => onItemSelected(item.id)
                            : null,
                        borderRadius: AppRadius.mediumAll,
                        child: Container(
                          height: 44,
                          padding: const EdgeInsets.symmetric(
                            horizontal: AppSpacing.s12,
                          ),
                          child: Row(
                            children: [
                              Icon(
                                isSelected
                                    ? (item.activeIcon ?? item.icon)
                                    : item.icon,
                                size: 20,
                                color: foregroundColor,
                              ),
                              const SizedBox(width: AppSpacing.s12),
                              Expanded(
                                child: Text(
                                  item.label,
                                  style: theme.textTheme.bodyMedium?.copyWith(
                                    color: foregroundColor,
                                    fontWeight: isSelected
                                        ? AppTypography.semiBold
                                        : AppTypography.medium,
                                  ),
                                  overflow: TextOverflow.ellipsis,
                                ),
                              ),
                              if (item.badgeCount != null &&
                                  item.badgeCount! > 0) ...[
                                const SizedBox(width: AppSpacing.s8),
                                Container(
                                  padding: const EdgeInsets.symmetric(
                                    horizontal: 6,
                                    vertical: 2,
                                  ),
                                  decoration: BoxDecoration(
                                    color: colorScheme.primary,
                                    borderRadius: BorderRadius.circular(10),
                                  ),
                                  child: Text(
                                    '${item.badgeCount}',
                                    style: theme.textTheme.labelSmall?.copyWith(
                                      color: colorScheme.onPrimary,
                                      fontWeight: AppTypography.bold,
                                    ),
                                  ),
                                ),
                              ] else if (item.badgeText != null &&
                                  item.badgeText!.isNotEmpty) ...[
                                const SizedBox(width: AppSpacing.s8),
                                Container(
                                  padding: const EdgeInsets.symmetric(
                                    horizontal: 6,
                                    vertical: 2,
                                  ),
                                  decoration: BoxDecoration(
                                    color: colorScheme.primaryContainer,
                                    borderRadius: BorderRadius.circular(10),
                                  ),
                                  child: Text(
                                    item.badgeText!,
                                    style: theme.textTheme.labelSmall?.copyWith(
                                      color: colorScheme.onPrimaryContainer,
                                      fontWeight: AppTypography.bold,
                                    ),
                                  ),
                                ),
                              ],
                            ],
                          ),
                        ),
                      ),
                    ),
                  );
                },
              ),
            ),
            if (!compact && footer != null) ...[
              Divider(color: palette.border, height: 1),
              footer!,
            ],
          ],
        ),
      ),
    );
  }
}
