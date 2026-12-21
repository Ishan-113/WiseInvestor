import 'dart:ui' show ImageFilter;

import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';

/// Frosted navigation with a restrained silver edge light.
class AppNavGlass extends StatelessWidget {
  const AppNavGlass({super.key, required this.child, this.border});

  final Widget child;
  final BoxBorder? border;

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;
    final reflectedTint = Color.alphaBlend(
      const Color(0xFFCDD8D4).withValues(alpha: isDark ? 0.20 : 0.09),
      palette.surface,
    );
    return ClipRect(
      child: BackdropFilter(
        filter: ImageFilter.blur(sigmaX: 9, sigmaY: 9),
        child: DecoratedBox(
          decoration: BoxDecoration(
            border: border,
            gradient: LinearGradient(
              begin: Alignment.topLeft,
              end: Alignment.bottomRight,
              stops: const [0, 0.65, 1],
              colors: [
                reflectedTint.withValues(alpha: 0.94),
                palette.surface.withValues(alpha: isDark ? 0.91 : 0.88),
                palette.surfaceSubtle.withValues(alpha: 0.97),
              ],
            ),
          ),
          child: child,
        ),
      ),
    );
  }
}
