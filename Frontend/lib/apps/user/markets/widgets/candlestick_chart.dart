import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_semantic_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../models/market_models.dart';

enum ChartDisplayMode {
  candlestick('Candles'),
  line('Line');

  const ChartDisplayMode(this.label);

  final String label;
}

/// Interactive OHLC Candlestick + Volume + Line chart with timeframe selection
/// and source-aware header badge.
class CandlestickChartWidget extends StatefulWidget {
  const CandlestickChartWidget({
    super.key,
    required this.chartData,
    required this.selectedTimeframe,
    required this.onTimeframeChanged,
    this.isLoading = false,
  });

  final InstrumentChartData chartData;
  final ChartTimeframe selectedTimeframe;
  final ValueChanged<ChartTimeframe> onTimeframeChanged;
  final bool isLoading;

  @override
  State<CandlestickChartWidget> createState() => _CandlestickChartWidgetState();
}

class _CandlestickChartWidgetState extends State<CandlestickChartWidget> {
  ChartDisplayMode _mode = ChartDisplayMode.candlestick;
  int? _inspectedIndex;

  @override
  void didUpdateWidget(covariant CandlestickChartWidget oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.selectedTimeframe != widget.selectedTimeframe ||
        oldWidget.chartData.tradingSymbol != widget.chartData.tradingSymbol) {
      _inspectedIndex = null;
    }
  }

  void _updateInspectedIndex(double localX, double width, int count) {
    if (count <= 0 || width <= 0) return;
    const leftPad = 56.0;
    const rightPad = 12.0;
    final plotWidth = math.max(1.0, width - leftPad - rightPad);
    final clamped = (localX - leftPad).clamp(0.0, plotWidth);
    final idx = ((clamped / plotWidth) * (count - 1)).round().clamp(
      0,
      count - 1,
    );
    if (_inspectedIndex != idx) {
      setState(() => _inspectedIndex = idx);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;
    final semantic = theme.extension<AppSemanticColors>();

    final candles = widget.chartData.candles;
    final isSimulated = widget.chartData.isSimulated;
    final activeCandle = candles.isEmpty
        ? null
        : candles[(_inspectedIndex ?? (candles.length - 1)).clamp(
            0,
            candles.length - 1,
          )];

    final bullishColor = semantic?.positive ?? const Color(0xFF16A34A);
    final bearishColor = semantic?.negative ?? const Color(0xFFDC2626);

    final subtitle =
        isSimulated && widget.selectedTimeframe == ChartTimeframe.oneYear
        ? 'Past 1 year (daily simulated candles)'
        : widget.selectedTimeframe.description;
    final sourceLabel = isSimulated
        ? 'Simulated Chart'
        : (candles.isNotEmpty && candles.first.source != null
              ? 'Source: ${candles.first.source}'
              : 'Backend OHLC');

    return AppCard(
      header: AppSectionHeader(
        title: 'Price & OHLC Chart',
        subtitle: subtitle,
        trailing: AppStatusBadge(
          label: sourceLabel,
          variant: isSimulated
              ? AppStatusVariant.neutral
              : AppStatusVariant.info,
          semanticsLabel: isSimulated
              ? 'Simulated historical chart data'
              : 'Backend OHLC chart data',
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          Wrap(
            spacing: AppSpacing.s8,
            runSpacing: AppSpacing.s8,
            alignment: WrapAlignment.spaceBetween,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Wrap(
                spacing: AppSpacing.s4,
                runSpacing: AppSpacing.s4,
                children: [
                  for (final tf in ChartTimeframe.values)
                    _TogglePill(
                      label: tf.label,
                      selected: tf == widget.selectedTimeframe,
                      semanticsLabel: 'Select ${tf.label} chart timeframe',
                      onTap: () => widget.onTimeframeChanged(tf),
                    ),
                ],
              ),
              Wrap(
                spacing: AppSpacing.s4,
                children: [
                  for (final mode in ChartDisplayMode.values)
                    _TogglePill(
                      label: mode.label,
                      selected: mode == _mode,
                      semanticsLabel: 'Switch to ${mode.label} chart view',
                      onTap: () => setState(() => _mode = mode),
                    ),
                ],
              ),
            ],
          ),
          if (widget.isLoading) ...[
            const SizedBox(height: AppSpacing.s12),
            const LinearProgressIndicator(),
          ],
          if (activeCandle != null) ...[
            const SizedBox(height: AppSpacing.s12),
            Container(
              padding: const EdgeInsets.all(AppSpacing.s12),
              decoration: BoxDecoration(
                color: palette.surfaceSubtle,
                borderRadius: AppRadius.mediumAll,
                border: Border.all(color: palette.border),
              ),
              child: Wrap(
                spacing: AppSpacing.s16,
                runSpacing: AppSpacing.s4,
                children: [
                  _OhlcStat(label: 'Period', value: activeCandle.label),
                  _OhlcStat(
                    label: 'O',
                    value: InrFormatter.format(activeCandle.open),
                  ),
                  _OhlcStat(
                    label: 'H',
                    value: InrFormatter.format(activeCandle.high),
                  ),
                  _OhlcStat(
                    label: 'L',
                    value: InrFormatter.format(activeCandle.low),
                  ),
                  _OhlcStat(
                    label: 'C',
                    value: InrFormatter.format(activeCandle.close),
                    valueColor: activeCandle.isBullish
                        ? bullishColor
                        : bearishColor,
                  ),
                  if (activeCandle.volume > 0)
                    _OhlcStat(
                      label: 'Vol',
                      value: _formatVolume(activeCandle.volume),
                    ),
                ],
              ),
            ),
          ],
          const SizedBox(height: AppSpacing.s12),
          if (candles.isEmpty && !widget.isLoading)
            AppEmptyState(
              title: 'No Chart Data',
              description:
                  widget.chartData.errorMessage ??
                  (isSimulated
                      ? 'Simulated historical candles are unavailable.'
                      : 'Historical OHLC candles are unavailable from the backend.'),
              padding: const EdgeInsets.symmetric(vertical: AppSpacing.s24),
            )
          else if (candles.isNotEmpty)
            Semantics(
              label:
                  'Interactive ${_mode.label} chart for ${widget.chartData.tradingSymbol} over ${widget.selectedTimeframe.label}. Tap or drag to inspect OHLC candles.',
              child: LayoutBuilder(
                builder: (context, constraints) {
                  return Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      GestureDetector(
                        behavior: HitTestBehavior.opaque,
                        onTapDown: (d) => _updateInspectedIndex(
                          d.localPosition.dx,
                          constraints.maxWidth,
                          candles.length,
                        ),
                        onHorizontalDragStart: (d) => _updateInspectedIndex(
                          d.localPosition.dx,
                          constraints.maxWidth,
                          candles.length,
                        ),
                        onHorizontalDragUpdate: (d) => _updateInspectedIndex(
                          d.localPosition.dx,
                          constraints.maxWidth,
                          candles.length,
                        ),
                        child: SizedBox(
                          width: double.infinity,
                          height: 230,
                          child: CustomPaint(
                            painter: _OhlcChartPainter(
                              candles: candles,
                              mode: _mode,
                              inspectedIndex: _inspectedIndex,
                              bullishColor: bullishColor,
                              bearishColor: bearishColor,
                              lineColor: palette.interactivePrimary,
                              gridColor: palette.border,
                              labelColor: palette.textSecondary,
                              surfaceColor: palette.surface,
                            ),
                          ),
                        ),
                      ),
                      const SizedBox(height: AppSpacing.s4),
                      Padding(
                        padding: const EdgeInsets.only(left: 56, right: 12),
                        child: Row(
                          mainAxisAlignment: MainAxisAlignment.spaceBetween,
                          children: [
                            Text(
                              candles.first.label,
                              style: theme.textTheme.labelSmall?.copyWith(
                                color: palette.textSecondary,
                              ),
                            ),
                            if (candles.length >= 3)
                              Text(
                                candles[candles.length ~/ 2].label,
                                style: theme.textTheme.labelSmall?.copyWith(
                                  color: palette.textSecondary,
                                ),
                              ),
                            Text(
                              candles.last.label,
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
        ],
      ),
    );
  }

  String _formatVolume(int vol) {
    if (vol >= 10000000) {
      return '${(vol / 10000000).toStringAsFixed(2)}Cr';
    }
    if (vol >= 100000) {
      return '${(vol / 100000).toStringAsFixed(2)}L';
    }
    if (vol >= 1000) {
      return '${(vol / 1000).toStringAsFixed(1)}K';
    }
    return '$vol';
  }
}

class _OhlcStat extends StatelessWidget {
  const _OhlcStat({required this.label, required this.value, this.valueColor});

  final String label;
  final String value;
  final Color? valueColor;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(
          '$label ',
          style: theme.textTheme.labelSmall?.copyWith(
            color: palette.textSecondary,
          ),
        ),
        Text(
          value,
          style: AppTypography.financialNumber(
            fontSize: 12,
            fontWeight: FontWeight.w600,
            color: valueColor ?? palette.textPrimary,
          ),
        ),
      ],
    );
  }
}

class _TogglePill extends StatelessWidget {
  const _TogglePill({
    required this.label,
    required this.selected,
    required this.semanticsLabel,
    required this.onTap,
  });

  final String label;
  final bool selected;
  final String semanticsLabel;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    return Semantics(
      button: true,
      selected: selected,
      label: semanticsLabel,
      child: Material(
        color: selected ? palette.interactiveContainer : palette.surfaceSubtle,
        shape: RoundedRectangleBorder(
          borderRadius: AppRadius.smallAll,
          side: BorderSide(
            color: selected ? palette.interactivePrimary : palette.border,
          ),
        ),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onTap,
          child: Container(
            constraints: const BoxConstraints(minWidth: 36, minHeight: 34),
            padding: const EdgeInsets.symmetric(
              horizontal: AppSpacing.s8,
              vertical: AppSpacing.s4,
            ),
            alignment: Alignment.center,
            child: Text(
              label,
              style: theme.textTheme.labelMedium?.copyWith(
                color: selected
                    ? palette.onInteractiveContainer
                    : palette.textSecondary,
                fontWeight: selected ? FontWeight.w700 : FontWeight.w500,
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _OhlcChartPainter extends CustomPainter {
  const _OhlcChartPainter({
    required this.candles,
    required this.mode,
    required this.inspectedIndex,
    required this.bullishColor,
    required this.bearishColor,
    required this.lineColor,
    required this.gridColor,
    required this.labelColor,
    required this.surfaceColor,
  });

  final List<OhlcCandle> candles;
  final ChartDisplayMode mode;
  final int? inspectedIndex;
  final Color bullishColor;
  final Color bearishColor;
  final Color lineColor;
  final Color gridColor;
  final Color labelColor;
  final Color surfaceColor;

  @override
  void paint(Canvas canvas, Size size) {
    if (candles.isEmpty) return;

    const leftPad = 56.0;
    const rightPad = 12.0;
    const topPad = 10.0;
    const bottomPad = 10.0;

    final plotWidth = math.max(1.0, size.width - leftPad - rightPad);
    final totalPlotHeight = math.max(1.0, size.height - topPad - bottomPad);
    final priceHeight = totalPlotHeight * 0.78;
    final volumeTop = topPad + priceHeight + 8.0;
    final volumeHeight = math.max(1.0, totalPlotHeight - priceHeight - 8.0);

    var minPrice = candles.first.low;
    var maxPrice = candles.first.high;
    var maxVol = 0;
    for (final c in candles) {
      if (c.low < minPrice) minPrice = c.low;
      if (c.high > maxPrice) maxPrice = c.high;
      if (c.volume > maxVol) maxVol = c.volume;
    }

    final span = math.max(0.1, maxPrice - minPrice);
    final chartMin = math.max(0.0, minPrice - span * 0.08);
    final chartMax = maxPrice + span * 0.08;
    final chartSpan = math.max(0.1, chartMax - chartMin);

    final gridPaint = Paint()
      ..color = gridColor
      ..strokeWidth = 1.0;

    const ticks = 3;
    for (var i = 0; i <= ticks; i++) {
      final ratio = i / ticks;
      final y = topPad + priceHeight * (1.0 - ratio);
      canvas.drawLine(
        Offset(leftPad, y),
        Offset(leftPad + plotWidth, y),
        gridPaint,
      );

      final price = chartMin + chartSpan * ratio;
      final labelText = price >= 1000
          ? InrFormatter.format(price, decimalDigits: 0)
          : InrFormatter.format(price, decimalDigits: 1);

      final tp = TextPainter(
        text: TextSpan(
          text: labelText,
          style: AppTypography.financialNumber(
            fontSize: 10,
            fontWeight: FontWeight.w500,
            color: labelColor,
          ),
        ),
        textDirection: TextDirection.ltr,
      )..layout(maxWidth: leftPad - 6);

      tp.paint(canvas, Offset(leftPad - 6 - tp.width, y - tp.height / 2));
    }

    double yForPrice(double price) {
      final ratio = (price - chartMin) / chartSpan;
      return topPad + priceHeight * (1.0 - ratio);
    }

    final slotWidth = plotWidth / candles.length;
    final bodyWidth = math.max(3.0, math.min(12.0, slotWidth * 0.58));

    // Draw volume bars at bottom
    if (maxVol > 0) {
      for (var i = 0; i < candles.length; i++) {
        final c = candles[i];
        final xCenter = candles.length == 1
            ? leftPad + plotWidth / 2
            : leftPad + (i + 0.5) * slotWidth;
        final volRatio = c.volume / maxVol;
        final barH = volRatio * volumeHeight;
        final volColor = (c.isBullish ? bullishColor : bearishColor).withValues(
          alpha: 0.25,
        );
        canvas.drawRect(
          Rect.fromLTWH(
            xCenter - bodyWidth / 2,
            volumeTop + volumeHeight - barH,
            bodyWidth,
            barH,
          ),
          Paint()..color = volColor,
        );
      }
    }

    if (mode == ChartDisplayMode.candlestick) {
      for (var i = 0; i < candles.length; i++) {
        final c = candles[i];
        final xCenter = candles.length == 1
            ? leftPad + plotWidth / 2
            : leftPad + (i + 0.5) * slotWidth;
        final color = c.isBullish ? bullishColor : bearishColor;

        final yHigh = yForPrice(c.high);
        final yLow = yForPrice(c.low);
        final yOpen = yForPrice(c.open);
        final yClose = yForPrice(c.close);

        // Wick
        canvas.drawLine(
          Offset(xCenter, yHigh),
          Offset(xCenter, yLow),
          Paint()
            ..color = color
            ..strokeWidth = 1.4,
        );

        // Body
        final bodyTop = math.min(yOpen, yClose);
        final bodyBottom = math.max(yOpen, yClose);
        final bodyRect = Rect.fromLTRB(
          xCenter - bodyWidth / 2,
          bodyTop,
          xCenter + bodyWidth / 2,
          math.max(bodyTop + 2.0, bodyBottom),
        );
        canvas.drawRect(bodyRect, Paint()..color = color);
      }
    } else {
      final path = Path();
      final offsets = <Offset>[];
      for (var i = 0; i < candles.length; i++) {
        final x = candles.length == 1
            ? leftPad + plotWidth / 2
            : leftPad + (i + 0.5) * slotWidth;
        final y = yForPrice(candles[i].close);
        offsets.add(Offset(x, y));
        if (i == 0) {
          path.moveTo(x, y);
        } else {
          path.lineTo(x, y);
        }
      }

      if (offsets.length >= 2) {
        final area = Path.from(path)
          ..lineTo(offsets.last.dx, topPad + priceHeight)
          ..lineTo(offsets.first.dx, topPad + priceHeight)
          ..close();
        canvas.drawPath(
          area,
          Paint()
            ..shader =
                LinearGradient(
                  begin: Alignment.topCenter,
                  end: Alignment.bottomCenter,
                  colors: <Color>[
                    lineColor.withValues(alpha: 0.14),
                    lineColor.withValues(alpha: 0.0),
                  ],
                ).createShader(
                  Rect.fromLTWH(leftPad, topPad, plotWidth, priceHeight),
                ),
        );
        canvas.drawPath(
          path,
          Paint()
            ..color = lineColor
            ..strokeWidth = 2.0
            ..style = PaintingStyle.stroke,
        );
      }
    }

    if (inspectedIndex != null &&
        inspectedIndex! >= 0 &&
        inspectedIndex! < candles.length) {
      final idx = inspectedIndex!;
      final xCenter = candles.length == 1
          ? leftPad + plotWidth / 2
          : leftPad + (idx + 0.5) * slotWidth;
      final yClose = yForPrice(candles[idx].close);

      canvas.drawLine(
        Offset(xCenter, topPad),
        Offset(xCenter, topPad + totalPlotHeight),
        Paint()
          ..color = labelColor.withValues(alpha: 0.5)
          ..strokeWidth = 1.0,
      );
      canvas.drawCircle(
        Offset(xCenter, yClose),
        4.5,
        Paint()..color = lineColor,
      );
      canvas.drawCircle(
        Offset(xCenter, yClose),
        2.0,
        Paint()..color = surfaceColor,
      );
    }
  }

  @override
  bool shouldRepaint(covariant _OhlcChartPainter oldDelegate) {
    return oldDelegate.candles != candles ||
        oldDelegate.mode != mode ||
        oldDelegate.inspectedIndex != inspectedIndex ||
        oldDelegate.bullishColor != bullishColor ||
        oldDelegate.bearishColor != bearishColor ||
        oldDelegate.lineColor != lineColor ||
        oldDelegate.gridColor != gridColor;
  }
}
