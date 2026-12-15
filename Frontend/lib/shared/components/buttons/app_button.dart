import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_spacing.dart';

/// Visual style variants supported by [AppButton].
enum AppButtonVariant { primary, secondary, outlined, text }

/// Pre-configured button size options for [AppButton].
enum AppButtonSize { small, medium, large }

/// Reusable, production-grade button component adhering to the WiseInvestor
/// institutional financial software design system.
///
/// Supports primary, secondary, outlined, and text variants across small, medium,
/// and large sizes, with optional leading and trailing icons, loading state,
/// disabled handling, full-width layouts, tooltips, and accessibility semantics.
class AppButton extends StatelessWidget {
  const AppButton({
    super.key,
    required this.text,
    this.onPressed,
    this.variant = AppButtonVariant.primary,
    this.size = AppButtonSize.medium,
    this.icon,
    this.trailingIcon,
    this.isLoading = false,
    this.enabled = true,
    this.isFullWidth = false,
    this.tooltip,
    this.semanticsLabel,
  });

  /// Button label text.
  final String text;

  /// Callback when tapped. Button is disabled when null.
  final VoidCallback? onPressed;

  /// Visual presentation variant.
  final AppButtonVariant variant;

  /// Button size configuration.
  final AppButtonSize size;

  /// Optional leading icon widget.
  final Widget? icon;

  /// Optional trailing icon widget.
  final Widget? trailingIcon;

  /// Displays an inline loading indicator and disables user interaction when true.
  final bool isLoading;

  /// Explicitly enables or disables user interaction.
  final bool enabled;

  /// Expands button horizontally to fill available width when true.
  final bool isFullWidth;

  /// Optional tooltip message.
  final String? tooltip;

  /// Accessibility semantic label.
  final String? semanticsLabel;

  bool get _isDisabled => !enabled || isLoading || onPressed == null;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    // Size metrics
    final height = switch (size) {
      AppButtonSize.small => AppDensity.controlHeightSmall,
      AppButtonSize.medium => AppDensity.controlHeightMedium,
      AppButtonSize.large => AppDensity.controlHeightLarge,
    };

    final horizontalPadding = switch (size) {
      AppButtonSize.small => AppSpacing.s12,
      AppButtonSize.medium => AppSpacing.s16,
      AppButtonSize.large => 20.0,
    };

    final textStyle = switch (size) {
      AppButtonSize.small => theme.textTheme.labelMedium?.copyWith(
        fontWeight: FontWeight.w600,
      ),
      AppButtonSize.medium => theme.textTheme.labelLarge?.copyWith(
        fontWeight: FontWeight.w600,
      ),
      AppButtonSize.large => theme.textTheme.titleSmall?.copyWith(
        fontWeight: FontWeight.w600,
      ),
    };

    final iconSize = switch (size) {
      AppButtonSize.small => 16.0,
      AppButtonSize.medium => 18.0,
      AppButtonSize.large => 20.0,
    };

    // Color definitions per variant
    final backgroundColor = switch (variant) {
      AppButtonVariant.primary =>
        _isDisabled ? palette.disabledBackground : palette.interactivePrimary,
      AppButtonVariant.secondary =>
        _isDisabled ? palette.disabledBackground : palette.surfaceMuted,
      AppButtonVariant.outlined => Colors.transparent,
      AppButtonVariant.text => Colors.transparent,
    };

    final foregroundColor = switch (variant) {
      AppButtonVariant.primary =>
        _isDisabled ? palette.disabledForeground : palette.onInteractivePrimary,
      AppButtonVariant.secondary =>
        _isDisabled ? palette.disabledForeground : palette.textPrimary,
      AppButtonVariant.outlined =>
        _isDisabled ? palette.disabledForeground : palette.textPrimary,
      AppButtonVariant.text =>
        _isDisabled ? palette.disabledForeground : palette.interactiveLink,
    };

    final borderSide = switch (variant) {
      AppButtonVariant.outlined => BorderSide(
        color: _isDisabled ? palette.border : palette.borderStrong,
        width: AppBorderWidth.standard,
      ),
      _ => BorderSide.none,
    };

    final label = Text(
      text,
      maxLines: 1,
      overflow: TextOverflow.ellipsis,
      style: textStyle?.copyWith(color: foregroundColor),
    );

    Widget buttonContent = Row(
      mainAxisSize: MainAxisSize.min,
      mainAxisAlignment: MainAxisAlignment.center,
      crossAxisAlignment: CrossAxisAlignment.center,
      children: [
        if (isLoading) ...[
          SizedBox(
            width: iconSize,
            height: iconSize,
            child: CircularProgressIndicator(
              strokeWidth: 2,
              valueColor: AlwaysStoppedAnimation<Color>(foregroundColor),
            ),
          ),
          const SizedBox(width: AppSpacing.s8),
        ] else if (icon != null) ...[
          IconTheme(
            data: IconThemeData(size: iconSize, color: foregroundColor),
            child: icon!,
          ),
          const SizedBox(width: AppSpacing.s8),
        ],
        // Loose Flexible keeps the label able to ellipsize inside tight
        // layouts without forcing the button to claim the full parent width.
        Flexible(child: label),
        if (!isLoading && trailingIcon != null) ...[
          const SizedBox(width: AppSpacing.s8),
          IconTheme(
            data: IconThemeData(size: iconSize, color: foregroundColor),
            child: trailingIcon!,
          ),
        ],
      ],
    );

    if (isFullWidth) {
      buttonContent = Center(child: buttonContent);
    }

    Widget child = Material(
      color: backgroundColor,
      shape: RoundedRectangleBorder(
        borderRadius: AppRadius.mediumAll,
        side: borderSide,
      ),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: _isDisabled ? null : onPressed,
        borderRadius: AppRadius.mediumAll,
        child: Container(
          height: height,
          constraints: const BoxConstraints(minWidth: 48.0),
          padding: EdgeInsets.symmetric(horizontal: horizontalPadding),
          child: buttonContent,
        ),
      ),
    );

    if (tooltip != null && tooltip!.isNotEmpty) {
      child = Tooltip(message: tooltip!, child: child);
    }

    return Semantics(
      button: true,
      enabled: !_isDisabled,
      label: semanticsLabel ?? text,
      child: child,
    );
  }
}
