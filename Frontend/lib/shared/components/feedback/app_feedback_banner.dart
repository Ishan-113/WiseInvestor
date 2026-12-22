import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_semantic_colors.dart';
import '../../themes/app_spacing.dart';

/// Semantic variant options for [AppFeedbackBanner].
enum AppFeedbackVariant { success, warning, error, info }

/// Reusable feedback banner for success, warning, error, and informational messages.
class AppFeedbackBanner extends StatelessWidget {
  const AppFeedbackBanner({
    super.key,
    required this.message,
    this.title,
    this.useBrandColors = false,
    this.variant = AppFeedbackVariant.info,
    this.onDismiss,
    this.action,
    this.padding = const EdgeInsets.all(AppSpacing.s16),
  });

  /// Main feedback message.
  final String message;

  /// Optional bold title prefix.
  final String? title;

  /// Semantic variant styling.
  final AppFeedbackVariant variant;

  /// Optional dismiss callback (renders a close icon button when provided).
  final VoidCallback? onDismiss;

  /// Optional action button/widget.
  final Widget? action;

  /// Outer padding.
  final EdgeInsetsGeometry padding;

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
            AppFeedbackVariant.success =>
              semantic?.positiveSubtle ?? const Color(0xFFDCFCE7),
            AppFeedbackVariant.warning =>
              semantic?.warningSubtle ?? const Color(0xFFFEF3C7),
            AppFeedbackVariant.error =>
              semantic?.negativeSubtle ?? const Color(0xFFFEE2E2),
            AppFeedbackVariant.info =>
              semantic?.infoSubtle ?? const Color(0xFFE0F2FE),
          };

    final textColor = useBrandColors
        ? brand.interactivePrimary
        : switch (variant) {
            AppFeedbackVariant.success =>
              semantic?.positive ?? const Color(0xFF16A34A),
            AppFeedbackVariant.warning =>
              semantic?.warning ?? const Color(0xFFD97706),
            AppFeedbackVariant.error =>
              semantic?.negative ?? const Color(0xFFDC2626),
            AppFeedbackVariant.info =>
              semantic?.info ?? const Color(0xFF0284C7),
          };

    final iconData = switch (variant) {
      AppFeedbackVariant.success => Icons.check_circle_outline_rounded,
      AppFeedbackVariant.warning => Icons.warning_amber_rounded,
      AppFeedbackVariant.error => Icons.error_outline_rounded,
      AppFeedbackVariant.info => Icons.info_outline_rounded,
    };

    final borderColor = textColor.withValues(alpha: 0.3);

    return Semantics(
      label: '${variant.name}: ${title != null ? '$title: ' : ''}$message',
      child: Container(
        padding: padding,
        decoration: BoxDecoration(
          color: backgroundColor,
          borderRadius: AppRadius.mediumAll,
          border: Border.all(
            color: borderColor,
            width: AppBorderWidth.standard,
          ),
        ),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Icon(iconData, size: 20, color: textColor),
            const SizedBox(width: AppSpacing.s12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: [
                  if (title != null && title!.isNotEmpty) ...[
                    Text(
                      title!,
                      style: theme.textTheme.titleSmall?.copyWith(
                        color: textColor,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                    const SizedBox(height: 2.0),
                  ],
                  Text(
                    message,
                    style: theme.textTheme.bodyMedium?.copyWith(
                      color: textColor,
                    ),
                  ),
                  if (action != null) ...[
                    const SizedBox(height: AppSpacing.s8),
                    action!,
                  ],
                ],
              ),
            ),
            if (onDismiss != null) ...[
              const SizedBox(width: AppSpacing.s8),
              InkWell(
                onTap: onDismiss,
                borderRadius: AppRadius.smallAll,
                child: Padding(
                  padding: const EdgeInsets.all(AppSpacing.s4),
                  child: Icon(Icons.close_rounded, size: 18, color: textColor),
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}
