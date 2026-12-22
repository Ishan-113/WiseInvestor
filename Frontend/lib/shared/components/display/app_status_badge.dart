import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_semantic_colors.dart';
import '../../themes/app_spacing.dart';

/// Semantic variant options for [AppStatusBadge].
enum AppStatusVariant { neutral, success, warning, danger, info }

/// Reusable status indicator badge for financial and operational states.
class AppStatusBadge extends StatelessWidget {
  const AppStatusBadge({
    super.key,
    required this.label,
    this.useBrandColors = false,
    this.variant = AppStatusVariant.neutral,
    this.icon,
    this.semanticsLabel,
  });

  /// Status label text.
  final String label;

  /// Semantic variant styling.
  final AppStatusVariant variant;

  /// Optional leading status icon.
  final Widget? icon;

  /// Accessibility semantic label.
  final String? semanticsLabel;

  /// Use the brand palette without changing this status's meaning or icon.
  final bool useBrandColors;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final semantic = theme.extension<AppSemanticColors>();

    final brand = theme.brightness == Brightness.dark
        ? AppColors.dark
        : AppColors.light;
    final backgroundColor = useBrandColors
        ? brand.interactiveContainer
        : switch (variant) {
            AppStatusVariant.neutral =>
              semantic?.neutralSubtle ?? const Color(0xFFF1F5F9),
            AppStatusVariant.success =>
              semantic?.positiveSubtle ?? const Color(0xFFDCFCE7),
            AppStatusVariant.warning =>
              semantic?.warningSubtle ?? const Color(0xFFFEF3C7),
            AppStatusVariant.danger =>
              semantic?.negativeSubtle ?? const Color(0xFFFEE2E2),
            AppStatusVariant.info =>
              semantic?.infoSubtle ?? const Color(0xFFE0F2FE),
          };

    final textColor = useBrandColors
        ? brand.interactivePrimary
        : switch (variant) {
            AppStatusVariant.neutral =>
              semantic?.neutral ?? const Color(0xFF64748B),
            AppStatusVariant.success =>
              semantic?.positive ?? const Color(0xFF16A34A),
            AppStatusVariant.warning =>
              semantic?.warning ?? const Color(0xFFD97706),
            AppStatusVariant.danger =>
              semantic?.negative ?? const Color(0xFFDC2626),
            AppStatusVariant.info => semantic?.info ?? const Color(0xFF0284C7),
          };

    final borderColor = textColor.withValues(alpha: 0.25);

    final textWidget = Flexible(
      child: Text(
        label,
        maxLines: 1,
        overflow: TextOverflow.ellipsis,
        style: theme.textTheme.labelSmall?.copyWith(
          color: textColor,
          fontWeight: FontWeight.w600,
        ),
      ),
    );

    Widget badgeContent = Row(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.center,
      children: [
        if (icon != null) ...[
          IconTheme(
            data: IconThemeData(size: 12, color: textColor),
            child: icon!,
          ),
          const SizedBox(width: AppSpacing.s4),
        ],
        textWidget,
      ],
    );

    return Semantics(
      label: semanticsLabel ?? 'Status: $label',
      child: Container(
        padding: const EdgeInsets.symmetric(
          horizontal: AppSpacing.s8,
          vertical: AppSpacing.s2,
        ),
        decoration: BoxDecoration(
          color: backgroundColor,
          borderRadius: AppRadius.smallAll,
          border: Border.all(
            color: borderColor,
            width: AppBorderWidth.standard,
          ),
        ),
        child: badgeContent,
      ),
    );
  }
}
