import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_spacing.dart';
import 'app_nav_item.dart';

/// Reusable desktop sidebar navigation component.
class AppSidebarNav extends StatelessWidget {
  const AppSidebarNav({
    super.key,
    required this.items,
    required this.selectedId,
    required this.onItemSelected,
    this.header,
    this.footer,
    this.width = 260.0,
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

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colorScheme = theme.colorScheme;
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    return Container(
      width: width,
      decoration: BoxDecoration(
        color: palette.surface,
        border: Border(
          right: BorderSide(
            color: palette.border,
            width: AppBorderWidth.standard,
          ),
        ),
      ),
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
                    : (isInteractive ? palette.textPrimary : palette.textDisabled);

                return Padding(
                  padding: const EdgeInsets.only(bottom: AppSpacing.s4),
                  child: Material(
                    color: backgroundColor,
                    borderRadius: AppRadius.mediumAll,
                    child: InkWell(
                      onTap: isInteractive ? () => onItemSelected(item.id) : null,
                      borderRadius: AppRadius.mediumAll,
                      child: Container(
                        height: 44,
                        padding: const EdgeInsets.symmetric(
                          horizontal: AppSpacing.s12,
                        ),
                        child: Row(
                          children: [
                            Icon(
                              isSelected ? (item.activeIcon ?? item.icon) : item.icon,
                              size: 20,
                              color: foregroundColor,
                            ),
                            const SizedBox(width: AppSpacing.s12),
                            Expanded(
                              child: Text(
                                item.label,
                                style: theme.textTheme.bodyMedium?.copyWith(
                                  color: foregroundColor,
                                  fontWeight: isSelected ? FontWeight.w600 : FontWeight.w500,
                                ),
                                overflow: TextOverflow.ellipsis,
                              ),
                            ),
                            if (item.badgeCount != null && item.badgeCount! > 0) ...[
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
                                    fontWeight: FontWeight.bold,
                                  ),
                                ),
                              ),
                            ] else if (item.badgeText != null && item.badgeText!.isNotEmpty) ...[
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
                                    fontWeight: FontWeight.bold,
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
          if (footer != null) ...[
            Divider(color: palette.border, height: 1),
            footer!,
          ],
        ],
      ),
    );
  }
}
