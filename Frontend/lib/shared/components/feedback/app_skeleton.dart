import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_spacing.dart';

/// Reusable skeleton placeholder component for loading cards, rows, and data tables.
class AppSkeleton extends StatelessWidget {
  const AppSkeleton({
    super.key,
    this.width,
    this.height = 16.0,
    this.borderRadius = AppRadius.smallAll,
  });

  /// Width of the skeleton box.
  final double? width;

  /// Height of the skeleton box. Defaults to 16.0.
  final double height;

  /// Corner radius. Defaults to [AppRadius.smallAll].
  final BorderRadiusGeometry borderRadius;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    return Container(
      width: width,
      height: height,
      decoration: BoxDecoration(
        color: palette.surfaceMuted,
        borderRadius: borderRadius,
      ),
    );
  }
}
