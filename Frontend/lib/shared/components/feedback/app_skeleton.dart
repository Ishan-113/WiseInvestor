import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_spacing.dart';
import '../layout/app_card.dart';
import '../layout/app_divider.dart';
import '../table/app_data_table.dart';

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

/// Institutional skeleton placeholder for tabular lists and data tables.
class AppTableSkeleton extends StatelessWidget {
  const AppTableSkeleton({
    super.key,
    this.rows = 5,
    this.message,
    this.showHeader = true,
  });

  final int rows;
  final String? message;
  final bool showHeader;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    return Semantics(
      label: message ?? 'Loading table data',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          if (message != null && message!.isNotEmpty) ...[
            Text(
              message!,
              style: theme.textTheme.labelSmall?.copyWith(
                color: palette.textSecondary,
              ),
            ),
            const SizedBox(height: AppSpacing.s8),
          ],
          Container(
            decoration: BoxDecoration(
              color: palette.surface,
              borderRadius: AppRadius.mediumAll,
              border: Border.all(color: palette.border),
            ),
            clipBehavior: Clip.antiAlias,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                if (showHeader)
                  Container(
                    height: AppTableDensity.headerHeight,
                    padding: AppTableDensity.headerPadding,
                    decoration: BoxDecoration(
                      color: palette.surfaceSubtle,
                      border: Border(
                        bottom: BorderSide(color: palette.border),
                      ),
                    ),
                    child: const Row(
                      children: [
                        Expanded(flex: 3, child: AppSkeleton(width: 90, height: 10)),
                        SizedBox(width: AppTableDensity.columnGap),
                        Expanded(flex: 2, child: AppSkeleton(width: 64, height: 10)),
                        SizedBox(width: AppTableDensity.columnGap),
                        Expanded(
                          flex: 2,
                          child: Align(
                            alignment: Alignment.centerRight,
                            child: AppSkeleton(width: 56, height: 10),
                          ),
                        ),
                      ],
                    ),
                  ),
                for (var i = 0; i < rows; i++) ...[
                  Container(
                    constraints: const BoxConstraints(
                      minHeight: AppTableDensity.rowMinHeight,
                    ),
                    padding: AppTableDensity.cellPadding,
                    child: Row(
                      children: [
                        Expanded(
                          flex: 3,
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              AppSkeleton(
                                width: i.isEven ? 120 : 148,
                                height: 13,
                              ),
                              const SizedBox(height: AppSpacing.s4),
                              AppSkeleton(
                                width: i.isEven ? 180 : 156,
                                height: 11,
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(width: AppTableDensity.columnGap),
                        const Expanded(
                          flex: 2,
                          child: Align(
                            alignment: Alignment.centerLeft,
                            child: AppSkeleton(width: 68, height: 20),
                          ),
                        ),
                        const SizedBox(width: AppTableDensity.columnGap),
                        const Expanded(
                          flex: 2,
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.end,
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              AppSkeleton(width: 76, height: 13),
                              SizedBox(height: AppSpacing.s4),
                              AppSkeleton(width: 54, height: 11),
                            ],
                          ),
                        ),
                      ],
                    ),
                  ),
                  if (i < rows - 1) const AppDivider(),
                ],
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// Skeleton placeholder for summary/recommendation cards.
class AppCardSkeleton extends StatelessWidget {
  const AppCardSkeleton({
    super.key,
    this.height = 136,
    this.message,
    this.compact = false,
  });

  final double height;
  final String? message;
  final bool compact;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;
    final isCompact = compact || height < 72;

    return AppCard(
      child: ConstrainedBox(
        constraints: BoxConstraints(minHeight: height),
        child: isCompact
            ? Row(
                children: [
                  if (message != null && message!.isNotEmpty)
                    Expanded(
                      child: Text(
                        message!,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: theme.textTheme.labelSmall?.copyWith(
                          color: palette.textSecondary,
                        ),
                      ),
                    )
                  else
                    const Expanded(
                      child: AppSkeleton(width: 160, height: 14),
                    ),
                  const SizedBox(width: AppSpacing.s12),
                  const AppSkeleton(width: 84, height: 22),
                ],
              )
            : Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: [
                  if (message != null && message!.isNotEmpty)
                    Text(
                      message!,
                      style: theme.textTheme.labelSmall?.copyWith(
                        color: palette.textSecondary,
                      ),
                    )
                  else
                    const Row(
                      children: [
                        Expanded(child: AppSkeleton(width: 140, height: 14)),
                        SizedBox(width: AppSpacing.s12),
                        AppSkeleton(width: 60, height: 20),
                      ],
                    ),
                  const SizedBox(height: AppSpacing.s12),
                  const AppSkeleton(width: 210, height: 12),
                  const SizedBox(height: AppSpacing.s12),
                  const Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      AppSkeleton(width: 100, height: 12),
                      AppSkeleton(width: 84, height: 28),
                    ],
                  ),
                ],
              ),
      ),
    );
  }
}

/// Full dashboard skeleton replacing centered spinners on initial dashboard load.
class AppDashboardSkeleton extends StatelessWidget {
  const AppDashboardSkeleton({
    super.key,
    this.message = 'Loading investment dashboard...',
  });

  final String message;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    return SingleChildScrollView(
      padding: const EdgeInsets.all(AppSpacing.s20),
      child: Align(
        alignment: Alignment.topCenter,
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 1200),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                message,
                style: theme.textTheme.labelMedium?.copyWith(
                  color: palette.textSecondary,
                ),
              ),
              const SizedBox(height: AppSpacing.s12),
              const AppCardSkeleton(height: 112),
              const SizedBox(height: AppDensity.sectionGap),
              const AppCardSkeleton(height: 44),
              const SizedBox(height: AppDensity.sectionGap),
              LayoutBuilder(
                builder: (context, constraints) {
                  if (constraints.maxWidth >= 900) {
                    return const Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Expanded(
                          child: Column(
                            children: [
                              AppTableSkeleton(rows: 4, showHeader: true),
                              SizedBox(height: AppDensity.sectionGap),
                              AppTableSkeleton(rows: 4, showHeader: false),
                            ],
                          ),
                        ),
                        SizedBox(width: AppSpacing.s16),
                        Expanded(
                          child: Column(
                            children: [
                              AppCardSkeleton(height: 152),
                              SizedBox(height: AppDensity.sectionGap),
                              AppCardSkeleton(height: 180),
                            ],
                          ),
                        ),
                      ],
                    );
                  }
                  return const Column(
                    children: [
                      AppTableSkeleton(rows: 4, showHeader: true),
                      SizedBox(height: AppDensity.sectionGap),
                      AppCardSkeleton(height: 152),
                      SizedBox(height: AppDensity.sectionGap),
                      AppTableSkeleton(rows: 3, showHeader: false),
                    ],
                  );
                },
              ),
            ],
          ),
        ),
      ),
    );
  }
}
