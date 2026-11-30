import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_spacing.dart';

/// Reusable theme-aware divider component.
class AppDivider extends StatelessWidget {
  const AppDivider({
    super.key,
    this.height,
    this.thickness,
    this.indent,
    this.endIndent,
    this.color,
  });

  /// The divider's height spacing.
  final double? height;

  /// The thickness of the line. Defaults to [AppBorderWidth.standard].
  final double? thickness;

  /// Starting indentation.
  final double? indent;

  /// Ending indentation.
  final double? endIndent;

  /// Custom color override.
  final Color? color;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    return Divider(
      height: height ?? AppSpacing.s16,
      thickness: thickness ?? AppBorderWidth.standard,
      indent: indent,
      endIndent: endIndent,
      color: color ?? palette.border,
    );
  }
}
