import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_spacing.dart';

/// Frosted card with solid overrides for contrast-sensitive surfaces.
///
/// Supports internal padding, optional header/footer sections, custom borders,
/// and optional interactive tap/long-press callbacks.
class AppCard extends StatelessWidget {
  const AppCard({
    super.key,
    required this.child,
    this.header,
    this.footer,
    this.padding = AppSpacing.cardPadding,
    this.margin = EdgeInsets.zero,
    this.onTap,
    this.onLongPress,
    this.enabled = true,
    this.backgroundColor,
    this.borderColor,
    this.borderRadius,
    this.showHeaderDivider = false,
  });

  /// Main content widget.
  final Widget child;

  /// Optional header widget.
  final Widget? header;

  /// Optional footer widget.
  final Widget? footer;

  /// Internal content padding. Defaults to [AppSpacing.cardPadding].
  final EdgeInsetsGeometry padding;

  /// External margin. Defaults to [EdgeInsets.zero].
  final EdgeInsetsGeometry margin;

  /// Optional tap callback.
  final VoidCallback? onTap;

  /// Optional long-press callback.
  final VoidCallback? onLongPress;

  /// Whether tap interactions are enabled.
  final bool enabled;

  /// Optional background color override.
  final Color? backgroundColor;

  /// Optional border color override.
  final Color? borderColor;

  /// Optional corner radius override.
  final BorderRadiusGeometry? borderRadius;

  /// Whether to draw a divider below the header.
  ///
  /// Off by default so card headers read as a single compact toolbar rather
  /// than a separate section separated by rules.
  final bool showHeaderDivider;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final useFrost =
        backgroundColor == null &&
        !(MediaQuery.maybeOf(context)?.highContrast ?? false);
    final effectiveBg = useFrost
        ? Colors.transparent
        : (backgroundColor ?? palette.surface);
    final effectiveBorderColor =
        borderColor ??
        (useFrost
            ? const Color(0xFFC8D4D0).withValues(alpha: isDark ? 0.28 : 0.84)
            : palette.border);
    final effectiveRadius = borderRadius ?? AppRadius.largeAll;

    final isInteractive = enabled && (onTap != null || onLongPress != null);

    Widget content = Padding(
      padding: padding,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          if (header != null) ...[
            header!,
            const SizedBox(height: AppDensity.headerGap),
            if (showHeaderDivider) ...[
              Divider(color: palette.border, height: 1),
              const SizedBox(height: AppDensity.headerGap),
            ],
          ],
          child,
          if (footer != null) ...[
            const SizedBox(height: AppDensity.headerGap),
            Divider(color: palette.border, height: 1),
            const SizedBox(height: AppDensity.headerGap),
            footer!,
          ],
        ],
      ),
    );

    if (isInteractive) {
      content = InkWell(
        onTap: enabled ? onTap : null,
        onLongPress: enabled ? onLongPress : null,
        borderRadius: effectiveRadius.resolve(Directionality.of(context)),
        child: content,
      );
    }

    return Padding(
      padding: margin,
      child: Material(
        color: effectiveBg,
        elevation: AppElevation.none,
        shape: RoundedRectangleBorder(
          borderRadius: effectiveRadius,
          side: BorderSide(
            color: effectiveBorderColor,
            width: AppBorderWidth.standard,
          ),
        ),
        clipBehavior: Clip.antiAlias,
        child: useFrost
            ? Ink(
                key: const ValueKey('app-card-frosted-ink'),
                decoration: BoxDecoration(
                  gradient: AppColors.frostedCardGradient(isDark),
                ),
                child: content,
              )
            : content,
      ),
    );
  }
}
