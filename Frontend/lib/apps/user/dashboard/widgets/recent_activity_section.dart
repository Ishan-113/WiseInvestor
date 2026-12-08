import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../models/user_dashboard_models.dart';
import '../utils/inr_formatter.dart';

/// Concise list of recent demonstration investment activities with type filtering,
/// loading skeletons, and empty states.
class RecentActivitySection extends StatefulWidget {
  const RecentActivitySection({
    super.key,
    required this.activities,
    this.isLoading = false,
    this.maxItems = 5,
    this.onViewAll,
  });

  final List<ActivityTransaction> activities;
  final bool isLoading;
  final int? maxItems;
  final VoidCallback? onViewAll;

  @override
  State<RecentActivitySection> createState() => _RecentActivitySectionState();
}

class _RecentActivitySectionState extends State<RecentActivitySection> {
  ActivityType? _selectedFilter;

  AppStatusVariant _variantForType(ActivityType type) {
    return switch (type) {
      ActivityType.suggestion => AppStatusVariant.info,
      ActivityType.execution => AppStatusVariant.success,
      ActivityType.buy => AppStatusVariant.info,
      ActivityType.sip => AppStatusVariant.success,
      ActivityType.dividend => AppStatusVariant.success,
      ActivityType.sell => AppStatusVariant.warning,
    };
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    final filtered = _selectedFilter == null
        ? widget.activities
        : widget.activities
              .where((item) => item.type == _selectedFilter)
              .toList(growable: false);

    final visibleItems = widget.maxItems == null
        ? filtered
        : filtered.take(widget.maxItems!).toList(growable: false);

    final filterChips = <Widget>[
      _FilterChip(
        label: 'All',
        isSelected: _selectedFilter == null,
        onSelected: () => setState(() => _selectedFilter = null),
      ),
      for (final type in ActivityType.values)
        _FilterChip(
          label: type.label,
          isSelected: _selectedFilter == type,
          onSelected: () => setState(() => _selectedFilter = type),
        ),
    ];

    List<Widget> compactRow(List<Widget> chips) => [
      for (final chip in chips)
        Padding(
          padding: const EdgeInsets.only(right: AppSpacing.s4),
          child: chip,
        ),
    ];

    return AppCard(
      header: AppSectionHeader(
        title: 'Recent Activity',
        subtitle: 'Recommendation decisions, executions & order updates',
        trailing: widget.onViewAll == null
            ? null
            : AppButton(
                text: 'View all',
                variant: AppButtonVariant.text,
                size: AppButtonSize.small,
                onPressed: widget.onViewAll,
              ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          LayoutBuilder(
            builder: (context, constraints) {
              if (constraints.maxWidth < 520) {
                return SingleChildScrollView(
                  scrollDirection: Axis.horizontal,
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: compactRow(filterChips),
                  ),
                );
              }

              return Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(children: compactRow(filterChips.take(3).toList())),
                  const SizedBox(height: AppSpacing.s4),
                  Row(children: compactRow(filterChips.skip(3).toList())),
                ],
              );
            },
          ),
          const SizedBox(height: AppSpacing.s12),
          if (widget.isLoading)
            const _ActivityLoadingSkeleton()
          else if (visibleItems.isEmpty)
            AppEmptyState(
              icon: const Icon(Icons.receipt_long_outlined),
              title: _selectedFilter == null
                  ? 'No Recent Activity'
                  : 'No ${_selectedFilter!.label} Transactions',
              description: _selectedFilter == null
                  ? 'Investment transactions will appear here once recorded.'
                  : 'No ${_selectedFilter!.label.toLowerCase()} transactions match this filter.',
              padding: const EdgeInsets.symmetric(vertical: AppSpacing.s24),
              action: _selectedFilter == null
                  ? null
                  : AppButton(
                      text: 'Show all activity',
                      variant: AppButtonVariant.outlined,
                      size: AppButtonSize.small,
                      onPressed: () {
                        setState(() => _selectedFilter = null);
                      },
                    ),
            )
          else
            ListView.separated(
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              itemCount: visibleItems.length,
              separatorBuilder: (context, index) => const AppDivider(),
              itemBuilder: (context, index) {
                final item = visibleItems[index];
                return _ActivityRow(
                  item: item,
                  badgeVariant: _variantForType(item.type),
                  palette: palette,
                  theme: theme,
                );
              },
            ),
        ],
      ),
    );
  }
}

class _FilterChip extends StatelessWidget {
  const _FilterChip({
    required this.label,
    required this.isSelected,
    required this.onSelected,
  });

  final String label;
  final bool isSelected;
  final VoidCallback onSelected;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    return Semantics(
      button: true,
      selected: isSelected,
      label: 'Filter activity by $label',
      child: Material(
        color: isSelected
            ? palette.interactiveContainer
            : palette.surfaceSubtle,
        shape: RoundedRectangleBorder(
          borderRadius: AppRadius.smallAll,
          side: BorderSide(
            color: isSelected ? palette.interactivePrimary : palette.border,
            width: AppBorderWidth.standard,
          ),
        ),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onSelected,
          borderRadius: AppRadius.smallAll,
          child: Container(
            constraints: const BoxConstraints(minHeight: 30),
            padding: const EdgeInsets.symmetric(
              horizontal: AppSpacing.s8,
              vertical: AppSpacing.s4,
            ),
            alignment: Alignment.center,
            child: Text(
              label,
              style: theme.textTheme.labelMedium?.copyWith(
                color: isSelected
                    ? palette.onInteractiveContainer
                    : palette.textSecondary,
                fontWeight: isSelected ? FontWeight.w700 : FontWeight.w500,
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _ActivityRow extends StatelessWidget {
  const _ActivityRow({
    required this.item,
    required this.badgeVariant,
    required this.palette,
    required this.theme,
  });

  final ActivityTransaction item;
  final AppStatusVariant badgeVariant;
  final AppColorPalette palette;
  final ThemeData theme;

  @override
  Widget build(BuildContext context) {
    final formattedAmount = item.amount != null
        ? InrFormatter.format(item.amount!)
        : '—';
    final signedPrefix =
        item.amount != null && item.type == ActivityType.dividend ? '+' : '';

    return Semantics(
      label:
          '${item.type.label} ${item.instrumentName} on ${item.dateLabel} for $signedPrefix$formattedAmount',
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: AppSpacing.s12),
        child: LayoutBuilder(
          builder: (context, constraints) {
            if (constraints.maxWidth < 420) {
              return Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                mainAxisSize: MainAxisSize.min,
                children: [
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.center,
                    children: [
                      AppStatusBadge(
                        label: item.type.label,
                        variant: badgeVariant,
                      ),
                      const SizedBox(width: AppSpacing.s8),
                      Expanded(
                        child: Text(
                          item.instrumentName,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: theme.textTheme.bodyMedium?.copyWith(
                            color: palette.textPrimary,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                      ),
                      const SizedBox(width: AppSpacing.s8),
                      Text(
                        '$signedPrefix$formattedAmount',
                        style: AppTypography.financialNumber(
                          fontSize: 14,
                          fontWeight: FontWeight.w600,
                          color: palette.textPrimary,
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: AppSpacing.s4),
                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          '${item.instrumentSymbol} • ${item.dateLabel} • ${item.quantityLabel}',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: theme.textTheme.bodySmall?.copyWith(
                            color: palette.textSecondary,
                          ),
                        ),
                      ),
                      const SizedBox(width: AppSpacing.s8),
                      Flexible(
                        child: Text(
                          item.statusLabel,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          textAlign: TextAlign.end,
                          style: theme.textTheme.labelSmall?.copyWith(
                            color: palette.textSecondary,
                          ),
                        ),
                      ),
                    ],
                  ),
                ],
              );
            }

            return Row(
              crossAxisAlignment: CrossAxisAlignment.center,
              children: [
                AppStatusBadge(label: item.type.label, variant: badgeVariant),
                const SizedBox(width: AppSpacing.s12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Text(
                        item.instrumentName,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: theme.textTheme.bodyMedium?.copyWith(
                          color: palette.textPrimary,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                      const SizedBox(height: 2),
                      Text(
                        '${item.instrumentSymbol} • ${item.dateLabel} • ${item.quantityLabel}',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: theme.textTheme.bodySmall?.copyWith(
                          color: palette.textSecondary,
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(width: AppSpacing.s12),
                Flexible(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.end,
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Text(
                        '$signedPrefix$formattedAmount',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: AppTypography.financialNumber(
                          fontSize: 14,
                          fontWeight: FontWeight.w600,
                          color: palette.textPrimary,
                        ),
                      ),
                      const SizedBox(height: 2),
                      Text(
                        item.statusLabel,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: theme.textTheme.labelSmall?.copyWith(
                          color: palette.textSecondary,
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            );
          },
        ),
      ),
    );
  }
}

class _ActivityLoadingSkeleton extends StatelessWidget {
  const _ActivityLoadingSkeleton();

  @override
  Widget build(BuildContext context) {
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        for (var i = 0; i < 3; i++) ...[
          const Padding(
            padding: EdgeInsets.symmetric(vertical: AppSpacing.s12),
            child: Row(
              children: [
                AppSkeleton(width: 56, height: 24),
                SizedBox(width: AppSpacing.s12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      AppSkeleton(width: 180, height: 14),
                      SizedBox(height: AppSpacing.s4),
                      AppSkeleton(width: 130, height: 12),
                    ],
                  ),
                ),
                SizedBox(width: AppSpacing.s12),
                AppSkeleton(width: 84, height: 16),
              ],
            ),
          ),
          if (i < 2) const AppDivider(),
        ],
      ],
    );
  }
}
