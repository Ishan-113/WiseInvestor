import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_spacing.dart';

/// Reusable label/value information row for account details, portfolios, and profiles.
class AppInfoRow extends StatelessWidget {
  const AppInfoRow({
    super.key,
    required this.label,
    required this.value,
    this.labelWidget,
    this.valueWidget,
    this.leading,
    this.trailing,
    this.description,
    this.valueAlignment = TextAlign.end,
    this.padding = const EdgeInsets.symmetric(vertical: AppSpacing.s8),
  });

  /// Label text.
  final String label;

  /// Value text.
  final String value;

  /// Custom rich label widget.
  final Widget? labelWidget;

  /// Custom rich value widget.
  final Widget? valueWidget;

  /// Optional leading widget.
  final Widget? leading;

  /// Optional trailing widget.
  final Widget? trailing;

  /// Optional supporting description below label/value.
  final String? description;

  /// Alignment of the value text. Defaults to [TextAlign.end].
  final TextAlign valueAlignment;

  /// Padding. Defaults to vertical 8px.
  final EdgeInsetsGeometry padding;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final effectiveLabel = labelWidget ??
        Text(
          label,
          style: theme.textTheme.bodyMedium?.copyWith(
            color: palette.textSecondary,
          ),
        );

    final effectiveValue = valueWidget ??
        Text(
          value,
          style: theme.textTheme.bodyMedium?.copyWith(
            color: palette.textPrimary,
            fontWeight: FontWeight.w600,
          ),
          textAlign: valueAlignment,
        );

    final rowContent = Row(
      crossAxisAlignment: CrossAxisAlignment.center,
      children: [
        if (leading != null) ...[
          leading!,
          const SizedBox(width: AppSpacing.s12),
        ],
        Expanded(
          flex: 2,
          child: effectiveLabel,
        ),
        const SizedBox(width: AppSpacing.s16),
        Expanded(
          flex: 3,
          child: Align(
            alignment: switch (valueAlignment) {
              TextAlign.start => Alignment.centerLeft,
              TextAlign.center => Alignment.center,
              _ => Alignment.centerRight,
            },
            child: effectiveValue,
          ),
        ),
        if (trailing != null) ...[
          const SizedBox(width: AppSpacing.s12),
          trailing!,
        ],
      ],
    );

    if (description != null && description!.isNotEmpty) {
      return Padding(
        padding: padding,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          children: [
            rowContent,
            const SizedBox(height: 2.0),
            Padding(
              padding: EdgeInsets.only(left: leading != null ? 36.0 : 0.0),
              child: Text(
                description!,
                style: theme.textTheme.labelSmall?.copyWith(
                  color: palette.textSecondary,
                ),
              ),
            ),
          ],
        ),
      );
    }

    return Padding(
      padding: padding,
      child: rowContent,
    );
  }
}
