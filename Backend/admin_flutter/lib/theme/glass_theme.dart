import 'dart:math' as math;
import 'dart:ui';
import 'package:material_ui/material_ui.dart';

class GlassColors {
  static const Color bg = Color(0xFFEEF2F9);
  static const Color sidebarBg = Color(0xE00C162C);
  static const Color sidebarHover = Color(0x18FFFFFF);
  static const Color sidebarActive = Color(0x403B82F6);
  static const Color sidebarText = Color(0xFFCBD5E1);
  static const Color sidebarMuted = Color(0xFF8294B4);

  static const Color textPrimary = Color(0xFF0F172A);
  static const Color textMuted = Color(0xFF64748B);
  static const Color border = Color(0x8CCBD5E1);

  static const Color blue = Color(0xFF2563EB);
  static const Color green = Color(0xFF16A34A);
  static const Color purple = Color(0xFF7C3AED);
  static const Color orange = Color(0xFFEA580C);
  static const Color red = Color(0xFFDC2626);
}

ThemeData buildGlassTheme() {
  return ThemeData(
    useMaterial3: true,
    scaffoldBackgroundColor: GlassColors.bg,
    colorScheme: ColorScheme.fromSeed(
      seedColor: GlassColors.blue,
      brightness: Brightness.light,
    ),
    fontFamilyFallback: const ['Inter', 'Segoe UI', 'Roboto', 'sans-serif'],
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: Colors.white.withValues(alpha: 0.78),
      contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 11),
      border: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: const BorderSide(color: GlassColors.border),
      ),
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: const BorderSide(color: GlassColors.border),
      ),
      focusedBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: const BorderSide(color: GlassColors.blue, width: 1.5),
      ),
    ),
  );
}

class AmbientGlassCanvas extends StatelessWidget {
  final Widget child;
  const AmbientGlassCanvas({super.key, required this.child});

  @override
  Widget build(BuildContext context) {
    return Stack(
      children: [
        Container(color: GlassColors.bg),
        const Positioned.fill(
          child: CustomPaint(painter: _AmbientMeshPainter()),
        ),
        child,
      ],
    );
  }
}

class _AmbientMeshPainter extends CustomPainter {
  const _AmbientMeshPainter();

  @override
  void paint(Canvas canvas, Size size) {
    void glow(Offset center, double radius, Color color) {
      final paint = Paint()
        ..shader = RadialGradient(
          colors: [color, color.withValues(alpha: 0)],
        ).createShader(Rect.fromCircle(center: center, radius: radius));
      canvas.drawCircle(center, radius, paint);
    }

    final base = math.max(size.width, size.height);
    glow(Offset(size.width * 0.12, size.height * 0.12), base * 0.45,
        const Color(0x283B82F6));
    glow(Offset(size.width * 0.88, size.height * 0.14), base * 0.42,
        const Color(0x227C3AED));
    glow(Offset(size.width * 0.76, size.height * 0.86), base * 0.42,
        const Color(0x1816A34A));
    glow(Offset(size.width * 0.16, size.height * 0.84), base * 0.38,
        const Color(0x16EA580C));
  }

  @override
  bool shouldRepaint(covariant CustomPainter oldDelegate) => false;
}

class GlassCard extends StatelessWidget {
  final Widget child;
  final EdgeInsetsGeometry? padding;
  final double borderRadius;
  final double opacity;
  final Color? borderAccentLeft;

  const GlassCard({
    super.key,
    required this.child,
    this.padding,
    this.borderRadius = 16,
    this.opacity = 0.74,
    this.borderAccentLeft,
  });

  @override
  Widget build(BuildContext context) {
    return Container(
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(borderRadius),
        boxShadow: const [
          BoxShadow(
            color: Color(0x100F172A),
            blurRadius: 28,
            offset: Offset(0, 8),
          ),
        ],
      ),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(borderRadius),
        child: BackdropFilter(
          filter: ImageFilter.blur(sigmaX: 16, sigmaY: 16),
          child: Container(
            padding: padding ?? const EdgeInsets.all(18),
            decoration: BoxDecoration(
              color: Colors.white.withValues(alpha: opacity),
              borderRadius: BorderRadius.circular(borderRadius),
              border: Border.all(
                color: Colors.white.withValues(alpha: 0.85),
                width: 1.1,
              ),
            ),
            child: borderAccentLeft == null
                ? child
                : Container(
                    decoration: BoxDecoration(
                      border: Border(
                        left: BorderSide(color: borderAccentLeft!, width: 4),
                      ),
                    ),
                    padding: const EdgeInsets.only(left: 14),
                    child: child,
                  ),
          ),
        ),
      ),
    );
  }
}

class GlassBadge extends StatelessWidget {
  final String label;
  final Color color;

  const GlassBadge({super.key, required this.label, required this.color});

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.14),
        borderRadius: BorderRadius.circular(999),
        border: Border.all(color: color.withValues(alpha: 0.22)),
      ),
      child: Text(
        label,
        style: TextStyle(
          color: color.withValues(alpha: 0.95),
          fontSize: 11.5,
          fontWeight: FontWeight.w600,
        ),
      ),
    );
  }
}

class StatKpiCard extends StatelessWidget {
  final String label;
  final String value;
  final String badgeText;
  final IconData icon;
  final Color accent;
  final List<double> trend;

  const StatKpiCard({
    super.key,
    required this.label,
    required this.value,
    required this.badgeText,
    required this.icon,
    required this.accent,
    required this.trend,
  });

  @override
  Widget build(BuildContext context) {
    return GlassCard(
      padding: const EdgeInsets.all(18),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      label,
                      style: const TextStyle(
                        fontSize: 13,
                        fontWeight: FontWeight.w500,
                        color: GlassColors.textMuted,
                      ),
                    ),
                    const SizedBox(height: 6),
                    Text(
                      value,
                      style: const TextStyle(
                        fontSize: 28,
                        fontWeight: FontWeight.w700,
                        color: GlassColors.textPrimary,
                        letterSpacing: -0.5,
                      ),
                    ),
                  ],
                ),
              ),
              Container(
                width: 42,
                height: 42,
                decoration: BoxDecoration(
                  color: accent.withValues(alpha: 0.14),
                  borderRadius: BorderRadius.circular(12),
                  border: Border.all(color: Colors.white.withValues(alpha: 0.7)),
                ),
                child: Icon(icon, color: accent, size: 20),
              ),
            ],
          ),
          const SizedBox(height: 10),
          GlassBadge(label: badgeText, color: accent),
          const SizedBox(height: 12),
          SizedBox(
            height: 36,
            width: double.infinity,
            child: CustomPaint(
              painter: _SparklinePainter(points: trend, color: accent),
            ),
          ),
        ],
      ),
    );
  }
}

class _SparklinePainter extends CustomPainter {
  final List<double> points;
  final Color color;

  _SparklinePainter({required this.points, required this.color});

  @override
  void paint(Canvas canvas, Size size) {
    if (points.length < 2) return;
    final minVal = points.reduce(math.min);
    final maxVal = points.reduce(math.max);
    final span = (maxVal - minVal).abs() < 0.001 ? 1.0 : (maxVal - minVal);

    final path = Path();
    final fillPath = Path();
    for (int i = 0; i < points.length; i++) {
      final x = (i / (points.length - 1)) * size.width;
      final norm = (points[i] - minVal) / span;
      final y = size.height - 4 - norm * (size.height - 8);
      if (i == 0) {
        path.moveTo(x, y);
        fillPath.moveTo(x, size.height);
        fillPath.lineTo(x, y);
      } else {
        final prevX = ((i - 1) / (points.length - 1)) * size.width;
        final prevNorm = (points[i - 1] - minVal) / span;
        final prevY = size.height - 4 - prevNorm * (size.height - 8);
        final ctrlX = (prevX + x) / 2;
        path.cubicTo(ctrlX, prevY, ctrlX, y, x, y);
        fillPath.cubicTo(ctrlX, prevY, ctrlX, y, x, y);
      }
    }
    fillPath.lineTo(size.width, size.height);
    fillPath.close();

    final fillPaint = Paint()
      ..shader = LinearGradient(
        begin: Alignment.topCenter,
        end: Alignment.bottomCenter,
        colors: [color.withValues(alpha: 0.24), color.withValues(alpha: 0.01)],
      ).createShader(Offset.zero & size);
    canvas.drawPath(fillPath, fillPaint);

    final strokePaint = Paint()
      ..color = color
      ..strokeWidth = 2.2
      ..style = PaintingStyle.stroke
      ..strokeCap = StrokeCap.round;
    canvas.drawPath(path, strokePaint);
  }

  @override
  bool shouldRepaint(covariant _SparklinePainter oldDelegate) =>
      oldDelegate.points != points || oldDelegate.color != color;
}

class AnalyticsLineChart extends StatelessWidget {
  final List<double> primarySeries;
  final List<double> secondarySeries;
  final List<String> labels;

  const AnalyticsLineChart({
    super.key,
    required this.primarySeries,
    required this.secondarySeries,
    required this.labels,
  });

  @override
  Widget build(BuildContext context) {
    return CustomPaint(
      painter: _MultiLinePainter(
        primarySeries: primarySeries,
        secondarySeries: secondarySeries,
        labels: labels,
      ),
      child: const SizedBox.expand(),
    );
  }
}

class _MultiLinePainter extends CustomPainter {
  final List<double> primarySeries;
  final List<double> secondarySeries;
  final List<String> labels;

  _MultiLinePainter({
    required this.primarySeries,
    required this.secondarySeries,
    required this.labels,
  });

  @override
  void paint(Canvas canvas, Size size) {
    final chartHeight = size.height - 26;
    final gridPaint = Paint()
      ..color = GlassColors.border.withValues(alpha: 0.5)
      ..strokeWidth = 1;

    for (int i = 0; i <= 4; i++) {
      final y = (chartHeight / 4) * i + 4;
      canvas.drawLine(Offset(0, y), Offset(size.width, y), gridPaint);
    }

    final allVals = [...primarySeries, ...secondarySeries];
    if (allVals.isEmpty) return;
    final maxVal = math.max(1.0, allVals.reduce(math.max));

    void drawSeries(List<double> pts, Color color) {
      if (pts.length < 2) return;
      final path = Path();
      final fill = Path();
      for (int i = 0; i < pts.length; i++) {
        final x = (i / (pts.length - 1)) * size.width;
        final y = chartHeight - (pts[i] / maxVal) * (chartHeight - 12);
        if (i == 0) {
          path.moveTo(x, y);
          fill.moveTo(x, chartHeight);
          fill.lineTo(x, y);
        } else {
          final px = ((i - 1) / (pts.length - 1)) * size.width;
          final py = chartHeight - (pts[i - 1] / maxVal) * (chartHeight - 12);
          final cx = (px + x) / 2;
          path.cubicTo(cx, py, cx, y, x, y);
          fill.cubicTo(cx, py, cx, y, x, y);
        }
      }
      fill.lineTo(size.width, chartHeight);
      fill.close();
      canvas.drawPath(
        fill,
        Paint()
          ..shader = LinearGradient(
            begin: Alignment.topCenter,
            end: Alignment.bottomCenter,
            colors: [
              color.withValues(alpha: 0.18),
              color.withValues(alpha: 0.0),
            ],
          ).createShader(Rect.fromLTWH(0, 0, size.width, chartHeight)),
      );
      canvas.drawPath(
        path,
        Paint()
          ..color = color
          ..strokeWidth = 2.6
          ..style = PaintingStyle.stroke,
      );
    }

    drawSeries(secondarySeries, GlassColors.purple);
    drawSeries(primarySeries, GlassColors.blue);

    final style = const TextStyle(fontSize: 11, color: GlassColors.textMuted);
    for (int i = 0; i < labels.length; i++) {
      final tp = TextPainter(
        text: TextSpan(text: labels[i], style: style),
        textDirection: TextDirection.ltr,
      )..layout();
      final x = labels.length == 1
          ? 0.0
          : (i / (labels.length - 1)) * (size.width - tp.width);
      tp.paint(canvas, Offset(x, size.height - 18));
    }
  }

  @override
  bool shouldRepaint(covariant _MultiLinePainter oldDelegate) => true;
}

class DistributionSlice {
  final String label;
  final double value;
  final Color color;

  const DistributionSlice(this.label, this.value, this.color);
}

class DistributionDonutChart extends StatelessWidget {
  final List<DistributionSlice> slices;
  final String centerLabel;
  final String centerValue;

  const DistributionDonutChart({
    super.key,
    required this.slices,
    required this.centerLabel,
    required this.centerValue,
  });

  @override
  Widget build(BuildContext context) {
    final total = slices.fold<double>(0, (s, e) => s + e.value);
    return Column(
      children: [
        SizedBox(
          width: 170,
          height: 170,
          child: Stack(
            alignment: Alignment.center,
            children: [
              CustomPaint(
                size: const Size(170, 170),
                painter: _DonutPainter(slices: slices, total: total),
              ),
              Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    centerValue,
                    style: const TextStyle(
                      fontSize: 22,
                      fontWeight: FontWeight.w700,
                      color: GlassColors.textPrimary,
                    ),
                  ),
                  Text(
                    centerLabel,
                    style: const TextStyle(
                      fontSize: 11.5,
                      color: GlassColors.textMuted,
                    ),
                  ),
                ],
              ),
            ],
          ),
        ),
        const SizedBox(height: 16),
        Wrap(
          spacing: 14,
          runSpacing: 8,
          alignment: WrapAlignment.center,
          children: slices.map((s) {
            final pct = total > 0 ? ((s.value / total) * 100).round() : 0;
            return Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Container(
                  width: 10,
                  height: 10,
                  decoration: BoxDecoration(
                    color: s.color,
                    borderRadius: BorderRadius.circular(3),
                  ),
                ),
                const SizedBox(width: 6),
                Text(
                  '${s.label} ($pct%)',
                  style: const TextStyle(
                    fontSize: 12,
                    color: GlassColors.textPrimary,
                    fontWeight: FontWeight.w500,
                  ),
                ),
              ],
            );
          }).toList(),
        ),
      ],
    );
  }
}

class _DonutPainter extends CustomPainter {
  final List<DistributionSlice> slices;
  final double total;

  _DonutPainter({required this.slices, required this.total});

  @override
  void paint(Canvas canvas, Size size) {
    final rect = Offset.zero & size;
    final center = rect.center;
    final radius = (math.min(size.width, size.height) / 2) - 14;
    const stroke = 20.0;

    if (total <= 0) {
      canvas.drawCircle(
        center,
        radius,
        Paint()
          ..color = GlassColors.border
          ..style = PaintingStyle.stroke
          ..strokeWidth = stroke,
      );
      return;
    }

    double start = -math.pi / 2;
    for (final s in slices) {
      if (s.value <= 0) continue;
      final sweep = (s.value / total) * math.pi * 2;
      canvas.drawArc(
        Rect.fromCircle(center: center, radius: radius),
        start,
        math.max(0.02, sweep - 0.04),
        false,
        Paint()
          ..color = s.color
          ..style = PaintingStyle.stroke
          ..strokeWidth = stroke
          ..strokeCap = StrokeCap.round,
      );
      start += sweep;
    }
  }

  @override
  bool shouldRepaint(covariant _DonutPainter oldDelegate) => true;
}
