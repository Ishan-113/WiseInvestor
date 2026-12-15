import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_spacing.dart';

/// Reusable section heading component for dashboard modules, tables, cards, and settings.
class AppSectionHeader extends StatelessWidget {
  const AppSectionHeader({
    super.key,
    required this.title,
    this.subtitle,
    this.trailing,
    this.padding = EdgeInsets.zero,
  });

  /// Section title.
  final String title;

  /// Optional supporting description.
  final String? subtitle;

  /// Optional trailing action widget (e.g. "View All" button or filter).
  final Widget? trailing;

  /// Outer padding. Defaults to [EdgeInsets.zero].
  final EdgeInsetsGeometry padding;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final titleWidget = Text(
      title,
      style: theme.textTheme.titleMedium?.copyWith(
        fontWeight: FontWeight.w600,
        color: palette.textPrimary,
      ),
    );

    Widget? subWidget;
    if (subtitle != null && subtitle!.isNotEmpty) {
      subWidget = Text(
        subtitle!,
        maxLines: 1,
        overflow: TextOverflow.ellipsis,
        style: theme.textTheme.bodySmall?.copyWith(
          color: palette.textSecondary,
        ),
      );
    }

    final titleColumn = Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        titleWidget,
        if (subWidget != null) ...[
          const SizedBox(height: AppSpacing.s2),
          subWidget,
        ],
      ],
    );

    return Padding(
      padding: padding,
      child: trailing == null
          ? titleColumn
          : LayoutBuilder(
              builder: (context, constraints) {
                final isNarrow =
                    constraints.hasBoundedWidth && constraints.maxWidth < 440;
                if (isNarrow) {
                  return Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      titleColumn,
                      const SizedBox(height: AppSpacing.s8),
                      trailing!,
                    ],
                  );
                }
                return Row(
                  crossAxisAlignment: CrossAxisAlignment.center,
                  children: [
                    Expanded(child: titleColumn),
                    const SizedBox(width: AppSpacing.s12),
                    ConstrainedBox(
                      constraints: BoxConstraints(
                        maxWidth: constraints.hasBoundedWidth
                            ? (constraints.maxWidth * 0.65).clamp(
                                120.0,
                                double.infinity,
                              )
                            : double.infinity,
                      ),
                      child: trailing!,
                    ),
                  ],
                );
              },
            ),
    );
  }
}
