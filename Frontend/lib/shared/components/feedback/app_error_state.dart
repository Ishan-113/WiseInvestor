import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_semantic_colors.dart';
import '../../themes/app_spacing.dart';
import '../buttons/app_button.dart';

/// Reusable error state component for failed data loads or exceptions.
class AppErrorState extends StatelessWidget {
  const AppErrorState({
    super.key,
    this.title = 'Unable to Load Data',
    this.description = 'An error occurred while communicating with the server. Please try again.',
    this.onRetry,
    this.retryButtonText = 'Retry',
    this.padding = const EdgeInsets.all(AppSpacing.s32),
  });

  /// Error title heading.
  final String title;

  /// Error description.
  final String description;

  /// Optional retry callback. When provided, renders a retry button.
  final VoidCallback? onRetry;

  /// Label text for retry button. Defaults to 'Retry'.
  final String retryButtonText;

  /// Outer padding. Defaults to 32px all around.
  final EdgeInsetsGeometry padding;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final semantic = theme.extension<AppSemanticColors>();
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final errorColor = semantic?.negative ?? const Color(0xFFDC2626);

    return Center(
      child: Padding(
        padding: padding,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.center,
          children: [
            Icon(
              Icons.error_outline_rounded,
              size: 48,
              color: errorColor,
            ),
            const SizedBox(height: AppSpacing.s16),
            Text(
              title,
              style: theme.textTheme.titleLarge?.copyWith(
                fontWeight: FontWeight.w600,
                color: palette.textPrimary,
              ),
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: AppSpacing.s8),
            Text(
              description,
              style: theme.textTheme.bodyMedium?.copyWith(
                color: palette.textSecondary,
              ),
              textAlign: TextAlign.center,
            ),
            if (onRetry != null) ...[
              const SizedBox(height: AppSpacing.s24),
              AppButton(
                text: retryButtonText,
                onPressed: onRetry,
                variant: AppButtonVariant.secondary,
              ),
            ],
          ],
        ),
      ),
    );
  }
}
