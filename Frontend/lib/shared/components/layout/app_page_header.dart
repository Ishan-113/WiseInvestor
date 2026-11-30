import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_spacing.dart';

/// Reusable page-level heading component supporting titles, subtitles,
/// leading widgets, and trailing action areas.
class AppPageHeader extends StatelessWidget {
  const AppPageHeader({
    super.key,
    required this.title,
    this.subtitle,
    this.subtitleWidget,
    this.leading,
    this.trailing,
    this.actions,
    this.padding = EdgeInsets.zero,
  });

  /// Primary page title.
  final String title;

  /// Optional subtitle supporting text.
  final String? subtitle;

  /// Optional rich subtitle widget (alternative to [subtitle]).
  final Widget? subtitleWidget;

  /// Optional leading widget (e.g. back button or icon avatar).
  final Widget? leading;

  /// Optional single trailing action widget.
  final Widget? trailing;

  /// Optional list of trailing action widgets.
  final List<Widget>? actions;

  /// Outer padding. Defaults to [EdgeInsets.zero].
  final EdgeInsetsGeometry padding;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final titleText = Text(
      title,
      style: theme.textTheme.headlineMedium?.copyWith(
        fontWeight: FontWeight.w600,
        color: palette.textPrimary,
      ),
    );

    Widget? subWidget;
    if (subtitleWidget != null) {
      subWidget = subtitleWidget!;
    } else if (subtitle != null && subtitle!.isNotEmpty) {
      subWidget = Text(
        subtitle!,
        style: theme.textTheme.bodyMedium?.copyWith(
          color: palette.textSecondary,
        ),
      );
    }

    final titleColumn = Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        titleText,
        if (subWidget != null) ...[
          const SizedBox(height: AppSpacing.s4),
          subWidget,
        ],
      ],
    );

    List<Widget> trailingWidgets = <Widget>[];
    if (trailing != null) {
      trailingWidgets.add(trailing!);
    }
    if (actions != null && actions!.isNotEmpty) {
      for (final action in actions!) {
        if (trailingWidgets.isNotEmpty) {
          trailingWidgets.add(const SizedBox(width: AppSpacing.s8));
        }
        trailingWidgets.add(action);
      }
    }

    return Padding(
      padding: padding,
      child: LayoutBuilder(
        builder: (context, constraints) {
          // Responsive layout for constrained widths
          if (constraints.maxWidth < 480 && trailingWidgets.isNotEmpty) {
            return Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: [
                Row(
                  crossAxisAlignment: CrossAxisAlignment.center,
                  children: [
                    if (leading != null) ...[
                      leading!,
                      const SizedBox(width: AppSpacing.s12),
                    ],
                    Expanded(child: titleColumn),
                  ],
                ),
                const SizedBox(height: AppSpacing.s12),
                Row(
                  mainAxisAlignment: MainAxisAlignment.end,
                  children: trailingWidgets,
                ),
              ],
            );
          }

          return Row(
            crossAxisAlignment: CrossAxisAlignment.center,
            children: [
              if (leading != null) ...[
                leading!,
                const SizedBox(width: AppSpacing.s16),
              ],
              Expanded(child: titleColumn),
              if (trailingWidgets.isNotEmpty) ...[
                const SizedBox(width: AppSpacing.s16),
                Row(
                  mainAxisSize: MainAxisSize.min,
                  children: trailingWidgets,
                ),
              ],
            ],
          );
        },
      ),
    );
  }
}
