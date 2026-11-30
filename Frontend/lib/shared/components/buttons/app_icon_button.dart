import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_spacing.dart';
import 'app_button.dart';

/// Style variants for [AppIconButton].
enum AppIconButtonVariant {
  standard,
  outlined,
}

/// Reusable icon button component for compact interactions.
class AppIconButton extends StatelessWidget {
  const AppIconButton({
    super.key,
    required this.icon,
    this.onPressed,
    this.variant = AppIconButtonVariant.standard,
    this.size = AppButtonSize.medium,
    this.enabled = true,
    this.tooltip,
    this.semanticsLabel,
    this.iconColor,
  });

  /// Statically typed icon widget to display.
  final Widget icon;

  /// Callback when tapped. Disabled when null.
  final VoidCallback? onPressed;

  /// Visual style variant.
  final AppIconButtonVariant variant;

  /// Button dimension size.
  final AppButtonSize size;

  /// Explicitly enables or disables user interaction.
  final bool enabled;

  /// Tooltip text.
  final String? tooltip;

  /// Accessibility semantic label.
  final String? semanticsLabel;

  /// Custom icon color override.
  final Color? iconColor;

  bool get _isDisabled => !enabled || onPressed == null;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final buttonSize = switch (size) {
      AppButtonSize.small => 36.0,
      AppButtonSize.medium => 44.0,
      AppButtonSize.large => 52.0,
    };

    final iconDisplaySize = switch (size) {
      AppButtonSize.small => 18.0,
      AppButtonSize.medium => 20.0,
      AppButtonSize.large => 24.0,
    };

    final effectiveColor = iconColor ??
        (_isDisabled ? palette.disabledForeground : palette.textPrimary);

    final borderSide = switch (variant) {
      AppIconButtonVariant.outlined => BorderSide(
          color: _isDisabled ? palette.border : palette.borderStrong,
          width: AppBorderWidth.standard,
        ),
      AppIconButtonVariant.standard => BorderSide.none,
    };

    final backgroundColor = switch (variant) {
      AppIconButtonVariant.standard => Colors.transparent,
      AppIconButtonVariant.outlined => Colors.transparent,
    };

    final iconWidget = IconTheme(
      data: IconThemeData(
        size: iconDisplaySize,
        color: effectiveColor,
      ),
      child: icon,
    );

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
        child: SizedBox(
          width: buttonSize,
          height: buttonSize,
          child: Center(child: iconWidget),
        ),
      ),
    );

    if (tooltip != null && tooltip!.isNotEmpty) {
      child = Tooltip(
        message: tooltip!,
        child: child,
      );
    }

    return Semantics(
      button: true,
      enabled: !_isDisabled,
      label: semanticsLabel ?? tooltip,
      child: child,
    );
  }
}
