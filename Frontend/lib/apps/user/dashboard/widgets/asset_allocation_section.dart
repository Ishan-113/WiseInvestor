import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_semantic_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../models/user_dashboard_models.dart';
import '../utils/inr_formatter.dart';

/// Asset allocation visual chart and category breakdown card.
class AssetAllocationSection extends StatefulWidget {
  const AssetAllocationSection({
    super.key,
    required this.allocations,
    this.onViewDetails,
  });

  final List<AssetAllocationItem> allocations;
  final VoidCallback? onViewDetails;

  @override
  State<AssetAllocationSection> createState() => _AssetAllocationSectionState();
}

class _AssetAllocationSectionState extends State<AssetAllocationSection> {
  AssetCategoryId? _selectedCategory;

  Color _colorForCategory(
    AssetCategoryId id,
    AppSemanticColors? semantic,
    bool isDark,
  ) {
    return switch (id) {
      AssetCategoryId.domesticEquities =>
        isDark ? AppColors.professionalBlueSoft : AppColors.professionalBlue,
      AssetCategoryId.mutualFundsEtfs =>
        semantic?.info ?? const Color(0xFF0284C7),
      AssetCategoryId.fixedIncomeBonds =>
        semantic?.positive ?? const Color(0xFF16A34A),
      AssetCategoryId.goldCommodities =>
        semantic?.warning ?? const Color(0xFFD97706),
      AssetCategoryId.cashLiquid =>
        semantic?.neutral ?? const Color(0xFF64748B),
    };
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;
    final semantic = theme.extension<AppSemanticColors>();

    final totalPercent = widget.allocations.fold<double>(
      0.0,
      (sum, item) => sum + item.percentage,
    );
    final totalAmount = widget.allocations.fold<double>(
      0.0,
      (sum, item) => sum + item.amount,
    );

    AssetAllocationItem? selectedItem;
    if (_selectedCategory != null) {
      for (final item in widget.allocations) {
        if (item.id == _selectedCategory) {
          selectedItem = item;
          break;
        }
      }
    }

    return AppCard(
      header: AppSectionHeader(
        title: 'Asset Allocation',
        subtitle: 'Portfolio distribution by asset class',
        trailing: widget.onViewDetails == null
            ? null
            : AppButton(
                text: 'Details',
                variant: AppButtonVariant.text,
                size: AppButtonSize.small,
                onPressed: widget.onViewDetails,
              ),
      ),
      child: widget.allocations.isEmpty
          ? const AppEmptyState(
              icon: Icon(Icons.pie_chart_outline_rounded),
              title: 'No Asset Allocation Data',
              description: 'No active holdings found. Connect a broker account to view your portfolio breakdown.',
              padding: EdgeInsets.symmetric(vertical: AppSpacing.s24),
            )
          : LayoutBuilder(
              builder: (context, constraints) {
                final sideBySide = constraints.maxWidth >= 520;
                final donutSize = sideBySide ? 176.0 : 164.0;

                final donutWidget = Semantics(
                  label:
                      'Asset allocation chart totaling ${totalPercent.toStringAsFixed(1)}% '
                      'and ${InrFormatter.format(totalAmount)}',
                  child: Center(
                    child: SizedBox(
                      width: donutSize,
                      height: donutSize,
                      child: Stack(
                        alignment: Alignment.center,
                        children: [
                          CustomPaint(
                            size: Size.square(donutSize),
                            painter: _AllocationDonutPainter(
                              allocations: widget.allocations,
                              selectedId: _selectedCategory,
                              colorResolver: (id) =>
                                  _colorForCategory(id, semantic, isDark),
                              trackColor: palette.surfaceMuted,
                            ),
                          ),
                          Padding(
                            padding: const EdgeInsets.all(28),
                            child: Column(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                Text(
                                  selectedItem != null
                                      ? selectedItem.categoryName
                                      : 'Total Allocated',
                                  textAlign: TextAlign.center,
                                  maxLines: 2,
                                  overflow: TextOverflow.ellipsis,
                                  style: theme.textTheme.labelSmall?.copyWith(
                                    color: palette.textSecondary,
                                  ),
                                ),
                                const SizedBox(height: 2),
                                Text(
                                  selectedItem != null
                                      ? '${selectedItem.percentage.toStringAsFixed(1)}%'
                                      : '${totalPercent.toStringAsFixed(1)}%',
                                  style: AppTypography.financialNumber(
                                    fontSize: 18,
                                    fontWeight: FontWeight.w700,
                                    color: palette.textPrimary,
                                  ),
                                ),
                                const SizedBox(height: 2),
                                Text(
                                  InrFormatter.formatCompact(
                                    selectedItem?.amount ?? totalAmount,
                                  ),
                                  style: AppTypography.financialNumber(
                                    fontSize: 12,
                                    fontWeight: FontWeight.w500,
                                    color: palette.textSecondary,
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                );

                final legendList = Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    for (final item in widget.allocations) ...[
                      _AllocationRow(
                        item: item,
                        color: _colorForCategory(item.id, semantic, isDark),
                        isSelected: _selectedCategory == item.id,
                        onTap: () {
                          setState(() {
                            _selectedCategory = _selectedCategory == item.id
                                ? null
                                : item.id;
                          });
                        },
                      ),
                      const SizedBox(height: AppSpacing.s8),
                    ],
                    const AppDivider(),
                    const SizedBox(height: AppSpacing.s8),
                    Row(
                      children: [
                        Expanded(
                          child: Text(
                            'Total Allocation',
                            style: theme.textTheme.labelLarge?.copyWith(
                              color: palette.textPrimary,
                            ),
                          ),
                        ),
                        Text(
                          '${totalPercent.toStringAsFixed(1)}%',
                          style: AppTypography.financialNumber(
                            fontSize: 13,
                            fontWeight: FontWeight.w700,
                            color: palette.textPrimary,
                          ),
                        ),
                        const SizedBox(width: AppSpacing.s16),
                        Text(
                          InrFormatter.format(totalAmount),
                          style: AppTypography.financialNumber(
                            fontSize: 13,
                            fontWeight: FontWeight.w700,
                            color: palette.textPrimary,
                          ),
                        ),
                      ],
                    ),
                  ],
                );

                if (sideBySide) {
                  return Row(
                    crossAxisAlignment: CrossAxisAlignment.center,
                    children: [
                      donutWidget,
                      const SizedBox(width: AppSpacing.s24),
                      Expanded(child: legendList),
                    ],
                  );
                }

                return Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    donutWidget,
                    const SizedBox(height: AppSpacing.s16),
                    legendList,
                  ],
                );
              },
            ),
    );
  }
}

class _AllocationRow extends StatelessWidget {
  const _AllocationRow({
    required this.item,
    required this.color,
    required this.isSelected,
    required this.onTap,
  });

  final AssetAllocationItem item;
  final Color color;
  final bool isSelected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    return Semantics(
      button: true,
      selected: isSelected,
      label:
          '${item.categoryName}: ${item.percentage.toStringAsFixed(1)}%, '
          '${InrFormatter.format(item.amount)}',
      child: Material(
        color: isSelected ? palette.interactiveContainer : Colors.transparent,
        borderRadius: AppRadius.smallAll,
        child: InkWell(
          onTap: onTap,
          borderRadius: AppRadius.smallAll,
          child: Padding(
            padding: const EdgeInsets.symmetric(
              horizontal: AppSpacing.s8,
              vertical: AppSpacing.s4,
            ),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Row(
                  children: [
                    Container(
                      width: 10,
                      height: 10,
                      decoration: BoxDecoration(
                        color: color,
                        borderRadius: BorderRadius.circular(2),
                      ),
                    ),
                    const SizedBox(width: AppSpacing.s8),
                    Expanded(
                      child: Text(
                        item.categoryName,
                        overflow: TextOverflow.ellipsis,
                        style: theme.textTheme.bodyMedium?.copyWith(
                          color: isSelected
                              ? palette.onInteractiveContainer
                              : palette.textPrimary,
                          fontWeight: isSelected
                              ? FontWeight.w600
                              : FontWeight.w500,
                        ),
                      ),
                    ),
                    const SizedBox(width: AppSpacing.s8),
                    Text(
                      '${item.percentage.toStringAsFixed(1)}%',
                      style: AppTypography.financialNumber(
                        fontSize: 13,
                        fontWeight: FontWeight.w600,
                        color: isSelected
                            ? palette.onInteractiveContainer
                            : palette.textSecondary,
                      ),
                    ),
                    const SizedBox(width: AppSpacing.s12),
                    Text(
                      InrFormatter.format(item.amount),
                      style: AppTypography.financialNumber(
                        fontSize: 13,
                        fontWeight: FontWeight.w600,
                        color: isSelected
                            ? palette.onInteractiveContainer
                            : palette.textPrimary,
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: AppSpacing.s4),
                ClipRRect(
                  borderRadius: BorderRadius.circular(2),
                  child: LinearProgressIndicator(
                    value: (item.percentage / 100).clamp(0.0, 1.0),
                    minHeight: 4,
                    backgroundColor: palette.surfaceMuted,
                    valueColor: AlwaysStoppedAnimation<Color>(color),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _AllocationDonutPainter extends CustomPainter {
  const _AllocationDonutPainter({
    required this.allocations,
    required this.selectedId,
    required this.colorResolver,
    required this.trackColor,
  });

  final List<AssetAllocationItem> allocations;
  final AssetCategoryId? selectedId;
  final Color Function(AssetCategoryId id) colorResolver;
  final Color trackColor;

  @override
  void paint(Canvas canvas, Size size) {
    final total = allocations.fold<double>(
      0.0,
      (sum, item) => sum + item.percentage,
    );
    if (total <= 0) return;

    final center = Offset(size.width / 2, size.height / 2);
    final baseStroke = 20.0;
    final radius = (math.min(size.width, size.height) - baseStroke) / 2;
    final rect = Rect.fromCircle(center: center, radius: radius);

    // Subtle background ring
    canvas.drawCircle(
      center,
      radius,
      Paint()
        ..color = trackColor
        ..style = PaintingStyle.stroke
        ..strokeWidth = baseStroke,
    );

    const gapRadians = 0.03;
    var startAngle = -math.pi / 2;

    for (final item in allocations) {
      final fraction = item.percentage / total;
      final sweep = math.max(0.0, fraction * 2 * math.pi - gapRadians);
      final isSelected = selectedId == item.id;
      final isDimmed = selectedId != null && !isSelected;

      final color = colorResolver(item.id);
      final paint = Paint()
        ..color = isDimmed ? color.withValues(alpha: 0.35) : color
        ..style = PaintingStyle.stroke
        ..strokeWidth = isSelected ? baseStroke + 4 : baseStroke
        ..strokeCap = StrokeCap.butt;

      if (sweep > 0) {
        canvas.drawArc(rect, startAngle + gapRadians / 2, sweep, false, paint);
      }
      startAngle += fraction * 2 * math.pi;
    }
  }

  @override
  bool shouldRepaint(covariant _AllocationDonutPainter oldDelegate) {
    return oldDelegate.allocations != allocations ||
        oldDelegate.selectedId != selectedId ||
        oldDelegate.trackColor != trackColor;
  }
}
