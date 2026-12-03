import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_semantic_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../models/user_dashboard_models.dart';
import '../utils/inr_formatter.dart';

/// Responsive, interactive portfolio performance chart with period selection.
class PortfolioPerformanceSection extends StatefulWidget {
  const PortfolioPerformanceSection({
    super.key,
    required this.performanceByTimeframe,
    this.initialTimeframe = PerformanceTimeframe.oneMonth,
    this.onTimeframeChanged,
  });

  final Map<PerformanceTimeframe, PerformanceSeries> performanceByTimeframe;
  final PerformanceTimeframe initialTimeframe;
  final ValueChanged<PerformanceTimeframe>? onTimeframeChanged;

  @override
  State<PortfolioPerformanceSection> createState() =>
      _PortfolioPerformanceSectionState();
}

class _PortfolioPerformanceSectionState
    extends State<PortfolioPerformanceSection> {
  late PerformanceTimeframe _selectedTimeframe;
  int? _inspectedIndex;

  @override
  void initState() {
    super.initState();
    _selectedTimeframe = widget.initialTimeframe;
  }

  PerformanceSeries get _activeSeries {
    final direct = widget.performanceByTimeframe[_selectedTimeframe];
    if (direct != null) return direct;
    if (widget.performanceByTimeframe.isNotEmpty) {
      return widget.performanceByTimeframe.values.first;
    }
    return PerformanceSeries(
      timeframe: _selectedTimeframe,
      points: const <PerformancePoint>[],
    );
  }

  void _selectTimeframe(PerformanceTimeframe timeframe) {
    if (_selectedTimeframe == timeframe) return;
    setState(() {
      _selectedTimeframe = timeframe;
      _inspectedIndex = null;
    });
    widget.onTimeframeChanged?.call(timeframe);
  }

  void _updateInspectedPoint(double localX, double chartWidth, int count) {
    if (count <= 1 || chartWidth <= 0) return;
    const leftPadding = 58.0;
    const rightPadding = 12.0;
    final plotWidth = math.max(1.0, chartWidth - leftPadding - rightPadding);
    final clampedX = (localX - leftPadding).clamp(0.0, plotWidth);
    final ratio = clampedX / plotWidth;
    final index = (ratio * (count - 1)).round().clamp(0, count - 1);
    if (_inspectedIndex != index) {
      setState(() {
        _inspectedIndex = index;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;
    final semantic = theme.extension<AppSemanticColors>();

    final series = _activeSeries;
    final points = series.points;
    final activePoint = points.isEmpty
        ? null
        : points[(_inspectedIndex ?? (points.length - 1)).clamp(
            0,
            points.length - 1,
          )];

    final isPositive = series.isPositive;
    final lineColor = isPositive
        ? (semantic?.positive ?? const Color(0xFF16A34A))
        : (semantic?.negative ?? const Color(0xFFDC2626));

    final periodChangeText =
        '${InrFormatter.format(series.changeAmount, signed: true)} (${InrFormatter.formatPercent(series.changePercent)})';

    return AppCard(
      header: AppSectionHeader(
        title: 'Portfolio Performance',
        subtitle:
            '${_selectedTimeframe.description} historical performance trend',
        trailing: points.isEmpty
            ? const AppStatusBadge(
                label: 'Unavailable',
                variant: AppStatusVariant.neutral,
              )
            : AppGainLossIndicator(
                text: periodChangeText,
                direction: isPositive
                    ? AppGainLossDirection.positive
                    : AppGainLossDirection.negative,
                fontSize: 13,
                semanticsLabel:
                    '${_selectedTimeframe.label} period change: $periodChangeText',
              ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          Wrap(
            spacing: AppSpacing.s12,
            runSpacing: AppSpacing.s8,
            alignment: WrapAlignment.spaceBetween,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              if (activePoint != null)
                Semantics(
                  liveRegion: true,
                  label:
                      'Selected valuation on ${activePoint.dateLabel}: ${InrFormatter.format(activePoint.value)}',
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Text(
                        _inspectedIndex != null
                            ? 'Point Valuation (${activePoint.dateLabel})'
                            : 'Period Ending (${activePoint.dateLabel})',
                        style: theme.textTheme.labelSmall?.copyWith(
                          color: palette.textSecondary,
                        ),
                      ),
                      const SizedBox(height: 2),
                      Text(
                        InrFormatter.format(activePoint.value),
                        style: AppTypography.financialNumber(
                          fontSize: 18,
                          fontWeight: FontWeight.w600,
                          color: palette.textPrimary,
                        ),
                      ),
                    ],
                  ),
                ),
              Wrap(
                spacing: AppSpacing.s4,
                runSpacing: AppSpacing.s4,
                children: [
                  for (final timeframe in PerformanceTimeframe.values)
                    _TimeframeChip(
                      timeframe: timeframe,
                      isSelected: timeframe == _selectedTimeframe,
                      onSelected: () => _selectTimeframe(timeframe),
                    ),
                ],
              ),
            ],
          ),
          const SizedBox(height: AppSpacing.s16),
          if (points.isEmpty)
            const AppEmptyState(
              icon: Icon(Icons.show_chart_rounded),
              title: 'Performance Chart Unavailable',
              description:
                  'No historical portfolio performance snapshots recorded.',
              padding: EdgeInsets.symmetric(vertical: AppSpacing.s24),
            )
          else
            Semantics(
              label:
                  'Portfolio performance chart for ${_selectedTimeframe.label}. '
                  'Starts at ${InrFormatter.format(series.startValue)} '
                  'and ends at ${InrFormatter.format(series.endValue)}, '
                  'a change of $periodChangeText. Tap or drag to inspect points.',
              child: LayoutBuilder(
                builder: (context, constraints) {
                  final chartHeight = constraints.maxWidth < 460
                      ? 190.0
                      : 220.0;
                  return Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      GestureDetector(
                        behavior: HitTestBehavior.opaque,
                        onTapDown: (details) => _updateInspectedPoint(
                          details.localPosition.dx,
                          constraints.maxWidth,
                          points.length,
                        ),
                        onHorizontalDragStart: (details) =>
                            _updateInspectedPoint(
                              details.localPosition.dx,
                              constraints.maxWidth,
                              points.length,
                            ),
                        onHorizontalDragUpdate: (details) =>
                            _updateInspectedPoint(
                              details.localPosition.dx,
                              constraints.maxWidth,
                              points.length,
                            ),
                        child: SizedBox(
                          width: double.infinity,
                          height: chartHeight,
                          child: CustomPaint(
                            painter: _PerformanceChartPainter(
                              points: points,
                              inspectedIndex: _inspectedIndex,
                              lineColor: lineColor,
                              gridColor: palette.border,
                              labelColor: palette.textSecondary,
                              surfaceColor: palette.surface,
                            ),
                          ),
                        ),
                      ),
                      const SizedBox(height: AppSpacing.s8),
                      _XAxisLabels(
                        points: points,
                        inspectedIndex: _inspectedIndex,
                        palette: palette,
                        theme: theme,
                      ),
                    ],
                  );
                },
              ),
            ),
        ],
      ),
    );
  }
}

class _TimeframeChip extends StatelessWidget {
  const _TimeframeChip({
    required this.timeframe,
    required this.isSelected,
    required this.onSelected,
  });

  final PerformanceTimeframe timeframe;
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
      label: 'Select ${timeframe.label} performance timeframe',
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
            constraints: const BoxConstraints(minWidth: 40, minHeight: 36),
            padding: const EdgeInsets.symmetric(
              horizontal: AppSpacing.s12,
              vertical: AppSpacing.s8,
            ),
            alignment: Alignment.center,
            child: Text(
              timeframe.label,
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

class _XAxisLabels extends StatelessWidget {
  const _XAxisLabels({
    required this.points,
    required this.inspectedIndex,
    required this.palette,
    required this.theme,
  });

  final List<PerformancePoint> points;
  final int? inspectedIndex;
  final AppColorPalette palette;
  final ThemeData theme;

  @override
  Widget build(BuildContext context) {
    if (points.isEmpty) return const SizedBox.shrink();
    final first = points.first.dateLabel;
    final middle = points[points.length ~/ 2].dateLabel;
    final last = points.last.dateLabel;

    final labelStyle = theme.textTheme.labelSmall?.copyWith(
      color: palette.textSecondary,
    );

    return Padding(
      padding: const EdgeInsets.only(left: 58.0, right: 12.0),
      child: Row(
        mainAxisAlignment: MainAxisAlignment.spaceBetween,
        children: [
          Text(first, style: labelStyle),
          if (points.length >= 3) Text(middle, style: labelStyle),
          Text(last, style: labelStyle),
        ],
      ),
    );
  }
}

class _PerformanceChartPainter extends CustomPainter {
  const _PerformanceChartPainter({
    required this.points,
    required this.inspectedIndex,
    required this.lineColor,
    required this.gridColor,
    required this.labelColor,
    required this.surfaceColor,
  });

  final List<PerformancePoint> points;
  final int? inspectedIndex;
  final Color lineColor;
  final Color gridColor;
  final Color labelColor;
  final Color surfaceColor;

  @override
  void paint(Canvas canvas, Size size) {
    if (points.isEmpty) return;

    const leftPadding = 58.0;
    const rightPadding = 12.0;
    const topPadding = 10.0;
    const bottomPadding = 10.0;

    final plotWidth = math.max(1.0, size.width - leftPadding - rightPadding);
    final plotHeight = math.max(1.0, size.height - topPadding - bottomPadding);

    var minVal = points.first.value;
    var maxVal = points.first.value;
    for (final p in points) {
      if (p.value < minVal) minVal = p.value;
      if (p.value > maxVal) maxVal = p.value;
    }

    final rawSpan = maxVal - minVal;
    final paddingSpan = rawSpan == 0
        ? math.max(1.0, maxVal * 0.05)
        : rawSpan * 0.14;
    final chartMin = math.max(0.0, minVal - paddingSpan);
    final chartMax = maxVal + paddingSpan;
    final chartSpan = math.max(1.0, chartMax - chartMin);

    final gridPaint = Paint()
      ..color = gridColor
      ..strokeWidth = 1.0;

    // Draw 4 horizontal reference lines + Y-axis labels
    const tickCount = 3;
    for (var i = 0; i <= tickCount; i++) {
      final ratio = i / tickCount;
      final y = topPadding + plotHeight * (1.0 - ratio);
      canvas.drawLine(
        Offset(leftPadding, y),
        Offset(leftPadding + plotWidth, y),
        gridPaint,
      );

      final tickValue = chartMin + chartSpan * ratio;
      final textPainter = TextPainter(
        text: TextSpan(
          text: InrFormatter.formatCompact(tickValue),
          style: AppTypography.financialNumber(
            fontSize: 10.5,
            fontWeight: FontWeight.w500,
            color: labelColor,
          ),
        ),
        textDirection: TextDirection.ltr,
      )..layout(maxWidth: leftPadding - 6);

      textPainter.paint(
        canvas,
        Offset(leftPadding - 6 - textPainter.width, y - textPainter.height / 2),
      );
    }

    final offsets = <Offset>[];
    for (var i = 0; i < points.length; i++) {
      final xRatio = points.length == 1 ? 0.5 : i / (points.length - 1);
      final yRatio = (points[i].value - chartMin) / chartSpan;
      final x = leftPadding + plotWidth * xRatio;
      final y = topPadding + plotHeight * (1.0 - yRatio);
      offsets.add(Offset(x, y));
    }

    if (offsets.length >= 2) {
      final linePath = Path()..moveTo(offsets.first.dx, offsets.first.dy);
      for (var i = 1; i < offsets.length; i++) {
        linePath.lineTo(offsets[i].dx, offsets[i].dy);
      }

      final areaPath = Path.from(linePath)
        ..lineTo(offsets.last.dx, topPadding + plotHeight)
        ..lineTo(offsets.first.dx, topPadding + plotHeight)
        ..close();

      final areaPaint = Paint()
        ..shader =
            LinearGradient(
              begin: Alignment.topCenter,
              end: Alignment.bottomCenter,
              colors: <Color>[
                lineColor.withValues(alpha: 0.14),
                lineColor.withValues(alpha: 0.0),
              ],
            ).createShader(
              Rect.fromLTWH(leftPadding, topPadding, plotWidth, plotHeight),
            );

      canvas.drawPath(areaPath, areaPaint);

      final strokePaint = Paint()
        ..color = lineColor
        ..strokeWidth = 2.2
        ..style = PaintingStyle.stroke
        ..strokeCap = StrokeCap.round
        ..strokeJoin = StrokeJoin.round;

      canvas.drawPath(linePath, strokePaint);
    }

    final activeIdx = (inspectedIndex ?? (offsets.length - 1)).clamp(
      0,
      offsets.length - 1,
    );
    final activeOffset = offsets[activeIdx];

    if (inspectedIndex != null) {
      final guidePaint = Paint()
        ..color = labelColor.withValues(alpha: 0.45)
        ..strokeWidth = 1.0;
      canvas.drawLine(
        Offset(activeOffset.dx, topPadding),
        Offset(activeOffset.dx, topPadding + plotHeight),
        guidePaint,
      );
    }

    // Highlight active/latest point
    canvas.drawCircle(activeOffset, 5.0, Paint()..color = lineColor);
    canvas.drawCircle(activeOffset, 2.5, Paint()..color = surfaceColor);
  }

  @override
  bool shouldRepaint(covariant _PerformanceChartPainter oldDelegate) {
    return oldDelegate.points != points ||
        oldDelegate.inspectedIndex != inspectedIndex ||
        oldDelegate.lineColor != lineColor ||
        oldDelegate.gridColor != gridColor ||
        oldDelegate.labelColor != labelColor ||
        oldDelegate.surfaceColor != surfaceColor;
  }
}
